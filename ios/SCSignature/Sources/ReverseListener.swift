import CryptoKit
import Foundation
import Network
import Security
import UIKit

/// PC-initiated direction. The listener starts with the foreground app and stops in the background.
final class ReverseListener {
    typealias State = (_ code: String?, _ address: String?, _ qr: String?) -> Void
    private let queue = DispatchQueue(label: "reverse-listener")
    private let onState: State
    private let onMessage: (Data) -> Void
    private let onDisconnect: () -> Void
    private var listener: NWListener?
    private var service: NetService?
    private var session: Session?
    private var fp = ""

    init(onState: @escaping State, onMessage: @escaping (Data) -> Void,
         onDisconnect: @escaping () -> Void = {}) {
        self.onState = onState; self.onMessage = onMessage; self.onDisconnect = onDisconnect
    }

    func start() -> Bool {
        if listener != nil { return true }
        do {
            let (identity, _, fingerprint) = try DeviceIdentity.loadOrCreate()
            fp = fingerprint
            let tls = NWProtocolTLS.Options()
            let sec = tls.securityProtocolOptions
            sec_protocol_options_set_min_tls_protocol_version(sec, .TLSv12)
            sec_protocol_options_set_local_identity(sec, sec_identity_create(identity)!)
            sec_protocol_options_set_peer_authentication_required(sec, true)
            sec_protocol_options_set_verify_block(sec, { _, trust, complete in
                let ref = sec_trust_copy_ref(trust).takeRetainedValue()
                let cert = (SecTrustCopyCertificateChain(ref) as? [SecCertificate])?.first
                complete(cert != nil)
            }, queue)
            let params = NWParameters(tls: tls, tcp: NWProtocolTCP.Options())
            let made = try NWListener(using: params, on: .any)
            made.newConnectionHandler = { [weak self] in self?.accept($0) }
            made.stateUpdateHandler = { [weak self, weak made] state in
                guard let self, let made else { return }
                if case .ready = state, let port = made.port {
                    self.publish(port: port)
                    let address = Self.address(port: port.rawValue)
                    let qr = address.map { "scsig://device?address=\($0)&id=\(self.fp.prefix(16))" }
                    DispatchQueue.main.async { self.onState(nil, address, qr) }
                }
            }
            listener = made
            made.start(queue: queue)
            return true
        } catch {
            stop(); return false
        }
    }

    func stop() {
        session?.close(notify: false); session = nil
        listener?.cancel(); listener = nil
        service?.stop(); service = nil
        DispatchQueue.main.async { self.onState(nil, nil, nil) }
    }

    func closeClient() { session?.close(notify: false); session = nil }
    func send(_ data: Data) -> Bool { session?.send(data) ?? false }

    private func publish(port: NWEndpoint.Port) {
        let record = ["v": Data("2".utf8), "path": Data("/pc".utf8), "tls": Data("1".utf8),
                      "id": Data(fp.prefix(16).utf8), "name": Data(UIDevice.current.model.utf8)]
        let s = NetService(domain: "local.", type: "_scsig-device._tcp.",
                           name: "SC Signature — \(UIDevice.current.model)", port: Int32(port.rawValue))
        s.setTXTRecord(NetService.data(fromTXTRecord: record)); s.publish(); service = s
    }

    private func accept(_ connection: NWConnection) {
        session?.close(notify: false)
        let s = Session(connection: connection, deviceFP: fp, nonce: Pairing.randomHex(16),
                        onCode: { [weak self] code in
            guard let self, let port = self.listener?.port else { return }
            let address = Self.address(port: port.rawValue)
            let qr = address.map { "scsig://device?address=\($0)&id=\(self.fp.prefix(16))" }
            DispatchQueue.main.async { self.onState(code, address, qr) }
        }, onMessage: onMessage, onClose: { [weak self] closed in
            guard let self, self.session === closed else { return }
            self.session = nil
            DispatchQueue.main.async { self.onDisconnect() }
        })
        session = s; s.start(queue: queue)
    }

    private static func address(port: UInt16) -> String? {
        var ptr: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&ptr) == 0, let first = ptr else { return nil }
        defer { freeifaddrs(ptr) }
        for item in sequence(first: first, next: { $0.pointee.ifa_next }) {
            let flags = Int32(item.pointee.ifa_flags)
            guard flags & IFF_UP != 0, flags & IFF_LOOPBACK == 0,
                  item.pointee.ifa_addr.pointee.sa_family == UInt8(AF_INET) else { continue }
            var addr = item.pointee.ifa_addr.pointee
            var host = [CChar](repeating: 0, count: Int(NI_MAXHOST))
            if getnameinfo(&addr, socklen_t(addr.sa_len), &host, socklen_t(host.count), nil, 0,
                           NI_NUMERICHOST) == 0 {
                let value = String(cString: host)
                if value.hasPrefix("10.") || value.hasPrefix("192.168.") || value.hasPrefix("172.") {
                    return "\(value):\(port)"
                }
            }
        }
        return nil
    }
}

private final class Session {
    private let connection: NWConnection
    private let deviceFP: String, nonce: String
    private let onCode: (String) -> Void
    private let onMessage: (Data) -> Void
    private let onClose: (Session) -> Void
    private var input = Data()
    private var websocket = false, authenticated = false
    private var closed = false
    private var pcFP = "", code = ""
    private var saved: PairedPC?

    init(connection: NWConnection, deviceFP: String, nonce: String,
         onCode: @escaping (String) -> Void, onMessage: @escaping (Data) -> Void,
         onClose: @escaping (Session) -> Void) {
        self.connection = connection; self.deviceFP = deviceFP; self.nonce = nonce
        self.onCode = onCode; self.onMessage = onMessage; self.onClose = onClose
    }

    func start(queue: DispatchQueue) {
        connection.stateUpdateHandler = { [weak self] state in
            if case .ready = state {
                guard let self, let fp = Self.peerFingerprint(self.connection) else {
                    self?.close(); return
                }
                self.pcFP = fp
                self.receive()
            }
            if case .failed = state { self?.close() }
        }
        connection.start(queue: queue)
    }

    func close(notify: Bool = true) {
        guard !closed else { return }
        closed = true; authenticated = false
        connection.cancel()
        if notify { onClose(self) }
    }

    func send(_ data: Data) -> Bool {
        guard authenticated, data.count <= 16 * 1024 else { return false }
        sendFrame(data); return true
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
            guard let end = input.range(of: Data("\r\n\r\n".utf8)) else {
                if input.count > 8192 { close() }; return
            }
            let head = input[..<end.upperBound]; input.removeSubrange(..<end.upperBound)
            guard let text = String(data: head, encoding: .utf8), text.hasPrefix("GET /pc "),
                  !text.lowercased().contains("\r\norigin:"),
                  let keyLine = text.split(separator: "\n").first(where: { $0.lowercased().hasPrefix("sec-websocket-key:") }),
                  let key = keyLine.split(separator: ":", maxSplits: 1).last?.trimmingCharacters(in: .whitespacesAndNewlines)
            else { close(); return }
            let digest = Insecure.SHA1.hash(data: Data((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").utf8))
            let accept = Data(digest).base64EncodedString()
            connection.send(content: Data(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n" +
                "Connection: Upgrade\r\nSec-WebSocket-Accept: \(accept)\r\n\r\n").utf8), completion: .contentProcessed { _ in })
            websocket = true; beginAuthentication()
        }
        while let frame = nextFrame() { handle(frame) }
        // A legal partial maximum-size frame is 16 KiB plus its mask/header. Complete coalesced
        // frames have already been consumed above, so anything larger is malformed.
        if input.count > 16 * 1024 + 14 { close(); input.removeAll() }
    }

    private func beginAuthentication() {
        guard !pcFP.isEmpty,
              let compare = Pairing.comparisonCode(pcFP: pcFP, deviceFP: deviceFP, nonce: nonce) else {
            close(); return
        }
        code = compare
        saved = PairingStore.load().first { $0.fp == pcFP }
        if saved == nil { onCode(compare) }
        var challenge: [String: Any] = ["type": "reverse_challenge", "v": 2, "nonce": nonce,
                                        "name": UIDevice.current.model]
        if let saved { challenge["device"] = saved.device; challenge["token"] = saved.token }
        sendJSON(challenge)
    }

    private static func peerFingerprint(_ connection: NWConnection) -> String? {
        guard let metadata = connection.metadata(definition: NWProtocolTLS.definition) as? NWProtocolTLS.Metadata else {
            return nil
        }
        var fingerprint: String?
        let ok = sec_protocol_metadata_access_peer_certificate_chain(metadata.securityProtocolMetadata) { certificate in
            guard fingerprint == nil else { return }
            let ref = sec_certificate_copy_ref(certificate).takeRetainedValue()
            fingerprint = Pairing.sha256Hex(SecCertificateCopyData(ref) as Data)
        }
        return ok ? fingerprint : nil
    }

    private func handle(_ data: Data) {
        if authenticated { onMessage(data); return }
        guard let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let type = obj["type"] as? String,
              let proof = obj["proof"] as? String,
              let key = Pairing.reverseKey(code: code, nonce: nonce),
              proof == Pairing.reverseProof("pc", key: key, pcFP: pcFP, deviceFP: deviceFP, nonce: nonce)
        else { close(); return }
        if type == "reverse_pair" {
            guard let device = obj["device"] as? String, let token = obj["token"] as? String,
                  device.range(of: "^[0-9a-f]{16}$", options: .regularExpression) != nil,
                  token.range(of: "^[0-9a-f]{64}$", options: .regularExpression) != nil else { close(); return }
            var list = PairingStore.load(); list.removeAll { $0.fp == pcFP }
            list.append(PairedPC(fp: pcFP, name: "PC", device: device, token: token, paired: Date()))
            PairingStore.save(list)
        } else if type != "reverse_accept" || saved == nil { close(); return }
        sendJSON(["type": "reverse_ready", "proof": Pairing.reverseProof(
            "device", key: key, pcFP: pcFP, deviceFP: deviceFP, nonce: nonce)])
        authenticated = true
    }

    private func sendJSON(_ object: [String: Any]) {
        guard let data = try? JSONSerialization.data(withJSONObject: object) else { return }
        sendFrame(data)
    }

    private func sendFrame(_ body: Data) {
        sendRawFrame(0x81, body)
    }

    private func sendRawFrame(_ first: UInt8, _ body: Data) {
        var frame = Data([first])
        if body.count < 126 { frame.append(UInt8(body.count)) }
        else { frame.append(126); frame.append(UInt8(body.count >> 8)); frame.append(UInt8(body.count & 255)) }
        frame.append(body)
        connection.send(content: frame, completion: .contentProcessed { _ in })
    }

    private func nextFrame() -> Data? {
        while true {
            guard input.count >= 2 else { return nil }
            let bytes = [UInt8](input.prefix(min(input.count, 14)))
            let opcode = bytes[0] & 0x0f
            guard bytes[0] & 0x80 != 0 else { close(); input.removeAll(); return nil }
            var length = Int(bytes[1] & 0x7f), at = 2
            if length == 126 {
                guard input.count >= 4 else { return nil }
                length = Int(bytes[2]) << 8 | Int(bytes[3]); at = 4
            } else if length == 127 { close(); return nil }
            guard bytes[1] & 0x80 != 0, length <= 16 * 1024 else {
                close(); input.removeAll(); return nil
            }
            guard input.count >= at + 4 + length else { return nil }
            let start = input.startIndex
            let maskStart = input.index(start, offsetBy: at)
            let bodyStart = input.index(maskStart, offsetBy: 4)
            let bodyEnd = input.index(bodyStart, offsetBy: length)
            let mask = [UInt8](input[maskStart..<bodyStart])
            var body = [UInt8](input[bodyStart..<bodyEnd])
            for i in body.indices { body[i] ^= mask[i % 4] }
            input.removeFirst(at + 4 + length)
            if opcode == 8 { close(); return nil }
            if opcode == 9 { sendRawFrame(0x8a, Data(body)); continue }
            if opcode == 10 { continue }
            guard opcode == 1 else { close(); return nil }
            return Data(body)
        }
    }
}
