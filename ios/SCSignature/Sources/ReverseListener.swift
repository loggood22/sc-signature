import CryptoKit
import Foundation
import Network
import Security
import UIKit

/// The PC -> device fallback. `Link` runs the same challenge / pair / hello conversation here as
/// it does on the device -> PC socket; this type only owns TLS, Bonjour and WebSocket framing.
final class ReverseListener {
    typealias Admit = (_ session: ReverseSession, _ pcFingerprint: String) -> Bool
    typealias Message = (_ session: ReverseSession, _ data: Data) -> Void

    private let queue = DispatchQueue(label: "reverse-listener")
    private let admit: Admit
    private let onMessage: Message
    private let onDisconnect: (ReverseSession) -> Void
    private var listener: NWListener?
    private var discoveryListener: NWListener?
    private var service: NetService?
    private(set) var fingerprint = ""
    private var sessions: [ObjectIdentifier: ReverseSession] = [:]

    init(admit: @escaping Admit, onMessage: @escaping Message,
         onDisconnect: @escaping (ReverseSession) -> Void = { _ in }) {
        self.admit = admit; self.onMessage = onMessage; self.onDisconnect = onDisconnect
    }

    func start() -> Bool {
        if listener != nil { return true }
        do {
            let (identity, _, fp) = try DeviceIdentity.loadOrCreate()
            fingerprint = fp
            let tls = NWProtocolTLS.Options()
            let sec = tls.securityProtocolOptions
            sec_protocol_options_set_min_tls_protocol_version(sec, .TLSv12)
            sec_protocol_options_set_local_identity(sec, sec_identity_create(identity)!)
            sec_protocol_options_set_peer_authentication_required(sec, true)
            sec_protocol_options_set_verify_block(sec, { _, trust, complete in
                let ref = sec_trust_copy_ref(trust).takeRetainedValue()
                complete((SecTrustCopyCertificateChain(ref) as? [SecCertificate])?.first != nil)
            }, queue)
            let made = try NWListener(using: NWParameters(tls: tls, tcp: NWProtocolTCP.Options()), on: .any)
            made.newConnectionHandler = { [weak self] in self?.accept($0) }
            made.stateUpdateHandler = { [weak self, weak made] state in
                guard let self, let made, case .ready = state, let port = made.port else { return }
                self.publish(port: port)
                self.startDirectDiscovery(port: port)
            }
            listener = made; made.start(queue: queue)
            return true
        } catch { stop(); return false }
    }

    func stop() {
        sessions.values.forEach { $0.close(notify: false) }; sessions.removeAll()
        listener?.cancel(); listener = nil
        discoveryListener?.cancel(); discoveryListener = nil
        service?.stop(); service = nil
    }

    func close(except kept: ReverseSession? = nil) {
        if let kept {
            sessions.values.filter { $0 !== kept }.forEach { $0.close(notify: false) }
            sessions = [ObjectIdentifier(kept): kept]
        } else {
            sessions.values.forEach { $0.close(notify: false) }
            sessions.removeAll()
        }
    }

    private func publish(port: NWEndpoint.Port) {
        // PC 0.6.0 accepts only v=3; v=2 was the removed six-digit comparison protocol.
        let record = ["v": Data("3".utf8), "path": Data("/pc".utf8), "tls": Data("1".utf8),
                      "id": Data(fingerprint.prefix(16).utf8), "name": Data(UIDevice.current.model.utf8)]
        let service = NetService(domain: "local.", type: "_scsig-device._tcp.",
                                 name: "SC Signature — \(UIDevice.current.model)", port: Int32(port.rawValue))
        service.setTXTRecord(NetService.data(fromTXTRecord: record)); service.publish(); self.service = service
    }

    /// PC 0.6.0 also broadcasts a nonce-bound local probe when mDNS is filtered by a VPN. This small
    /// responder is discovery only; the TLS WebSocket remains the authenticated transport.
    private func startDirectDiscovery(port: NWEndpoint.Port) {
        guard discoveryListener == nil else { return }
        do {
            let udp = try NWListener(using: .udp, on: NWEndpoint.Port(rawValue: 47_654)!)
            udp.newConnectionHandler = { [weak self] connection in
                guard let self else { connection.cancel(); return }
                connection.start(queue: self.queue)
                connection.receiveMessage { data, _, _, _ in
                    guard let data, let request = String(data: data, encoding: .utf8),
                          let nonce = Self.discoveryNonce(request) else { connection.cancel(); return }
                    let reply: [String: Any] = ["type": "scsig_device_v1", "v": 1, "proto": 3, "nonce": nonce,
                                                "name": UIDevice.current.model, "port": Int(port.rawValue),
                                                "id": String(self.fingerprint.prefix(16))]
                    guard let body = try? JSONSerialization.data(withJSONObject: reply) else { connection.cancel(); return }
                    connection.send(content: body, completion: .contentProcessed { _ in connection.cancel() })
                }
            }
            udp.start(queue: queue); discoveryListener = udp
        } catch {
            // Bonjour remains available; a failed UDP bind is never a pairing failure.
        }
    }

    private static func discoveryNonce(_ request: String) -> String? {
        let prefix = "SCSIG_DISCOVER_V1 "
        let nonce = request.hasPrefix(prefix) ? String(request.dropFirst(prefix.count)) : ""
        return nonce.range(of: "^[0-9a-f]{32}$", options: .regularExpression) != nil ? nonce : nil
    }

    private func accept(_ connection: NWConnection) {
        let session = ReverseSession(connection: connection, onMessage: { [weak self] session, data in
            self?.onMessage(session, data)
        }, onReady: { [weak self] session, fp in
            guard let self, self.sessions.count < 4, self.admit(session, fp) else { return false }
            self.sessions[ObjectIdentifier(session)] = session
            return true
        }, onClose: { [weak self] session in
            guard let self else { return }
            self.sessions.removeValue(forKey: ObjectIdentifier(session)); self.onDisconnect(session)
        })
        session.start(queue: queue)
    }
}

/// One mutual-TLS PC socket. Authentication stays in `Link` so both TCP directions share exact messages.
final class ReverseSession {
    private let connection: NWConnection
    private let onMessage: (ReverseSession, Data) -> Void
    private let onReady: (ReverseSession, String) -> Bool
    private let onClose: (ReverseSession) -> Void
    private var input = Data(), websocket = false, closed = false
    private(set) var pcFingerprint = ""

    init(connection: NWConnection, onMessage: @escaping (ReverseSession, Data) -> Void,
         onReady: @escaping (ReverseSession, String) -> Bool, onClose: @escaping (ReverseSession) -> Void) {
        self.connection = connection; self.onMessage = onMessage; self.onReady = onReady; self.onClose = onClose
    }

    func start(queue: DispatchQueue) {
        connection.stateUpdateHandler = { [weak self] state in
            guard let self else { return }
            if case .ready = state {
                guard let fp = Self.peerFingerprint(self.connection), self.onReady(self, fp) else { self.close(); return }
                self.pcFingerprint = fp; self.receive()
            } else if case .failed = state { self.close() }
        }
        connection.start(queue: queue)
    }

    func close(notify: Bool = true) {
        guard !closed else { return }; closed = true; connection.cancel()
        if notify { onClose(self) }
    }

    func send(_ data: Data) -> Bool {
        guard !closed, data.count <= 16 * 1024 else { return false }
        sendRawFrame(0x81, data); return true
    }

    private func receive() {
        connection.receive(minimumIncompleteLength: 1, maximumLength: 20 * 1024) { [weak self] data, _, done, error in
            guard let self else { return }
            if let data { self.input.append(data); self.process() }
            if error != nil || done { self.close() } else { self.receive() }
        }
    }

    private func process() {
        if !websocket {
            guard let end = input.range(of: Data("\r\n\r\n".utf8)) else { if input.count > 8192 { close() }; return }
            let head = input[..<end.upperBound]; input.removeSubrange(..<end.upperBound)
            guard let text = String(data: head, encoding: .utf8), text.hasPrefix("GET /pc "),
                  !text.lowercased().contains("\r\norigin:"),
                  let line = text.split(separator: "\n").first(where: { $0.lowercased().hasPrefix("sec-websocket-key:") }),
                  let key = line.split(separator: ":", maxSplits: 1).last?.trimmingCharacters(in: .whitespacesAndNewlines)
            else { close(); return }
            let digest = Insecure.SHA1.hash(data: Data((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").utf8))
            let response = "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: \(Data(digest).base64EncodedString())\r\n\r\n"
            connection.send(content: Data(response.utf8), completion: .contentProcessed { _ in }); websocket = true
        }
        while let frame = nextFrame() { onMessage(self, frame) }
        if input.count > 1024 * 1024 + 14 { input.removeAll(); close() }
    }

    private static func peerFingerprint(_ connection: NWConnection) -> String? {
        guard let metadata = connection.metadata(definition: NWProtocolTLS.definition) as? NWProtocolTLS.Metadata else { return nil }
        var fingerprint: String?
        let ok = sec_protocol_metadata_access_peer_certificate_chain(metadata.securityProtocolMetadata) { certificate in
            guard fingerprint == nil else { return }
            let ref = sec_certificate_copy_ref(certificate).takeRetainedValue()
            fingerprint = Pairing.sha256Hex(SecCertificateCopyData(ref) as Data)
        }
        return ok ? fingerprint : nil
    }

    private func sendRawFrame(_ first: UInt8, _ body: Data) {
        var frame = Data([first])
        if body.count < 126 { frame.append(UInt8(body.count)) }
        else { frame.append(126); frame.append(UInt8(body.count >> 8)); frame.append(UInt8(body.count & 255)) }
        frame.append(body); connection.send(content: frame, completion: .contentProcessed { _ in })
    }

    private func nextFrame() -> Data? {
        while true {
            guard input.count >= 2 else { return nil }
            let bytes = [UInt8](input.prefix(min(input.count, 14))), opcode = bytes[0] & 0x0f
            guard bytes[0] & 0x80 != 0 else { input.removeAll(); close(); return nil }
            var length = Int(bytes[1] & 0x7f), at = 2
            if length == 126 { guard input.count >= 4 else { return nil }; length = Int(bytes[2]) << 8 | Int(bytes[3]); at = 4 }
            else if length == 127 {
                guard input.count >= 10 else { return nil }
                let count = bytes[2..<10].reduce(UInt64(0)) { ($0 << 8) | UInt64($1) }
                guard count <= 1024 * 1024 else { close(); return nil }
                length = Int(count); at = 10
            }
            guard bytes[1] & 0x80 != 0, opcode < 8 || length <= 125 else { close(); return nil }
            guard input.count >= at + 4 + length else { return nil }
            let maskStart = input.index(input.startIndex, offsetBy: at), bodyStart = input.index(maskStart, offsetBy: 4)
            let bodyEnd = input.index(bodyStart, offsetBy: length), mask = [UInt8](input[maskStart..<bodyStart])
            var body = [UInt8](input[bodyStart..<bodyEnd]); for i in body.indices { body[i] ^= mask[i % 4] }
            input.removeFirst(at + 4 + length)
            if opcode == 8 { close(); return nil }
            if opcode == 9 { sendRawFrame(0x8a, Data(body)); continue }
            if opcode == 10 { continue }
            guard opcode == 1 else { close(); return nil }
            return Data(body)
        }
    }
}
