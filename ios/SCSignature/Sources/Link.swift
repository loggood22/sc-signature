import Foundation
import Network
import Observation
import UIKit

/// Finds the PC client over Bonjour (`_scsig._tcp`), connects by TLS WebSocket, pairs once with the code
/// shown on the PC (or logs in with the token from that pairing) and then listens. The token is sent only
/// to the certificate it was pinned to (docs/PROTOCOL.md "Connection"). The only things ever sent after
/// that: `command` (one tap = one message; the PC presses the key once or refuses) and the paired-device
/// `set_channel` setting. Selecting a channel never sends game input.
@Observable
final class Link {
    enum Phase: Equatable {
        case idle, searching, connecting(String), connected(String), needsPairing(String), demo, failed(String)

        var text: String {
            switch self {
            case .idle: return L("Not connected")
            case .searching: return L("Looking for the PC…")
            case .connecting(let n): return L("Connecting to %@…", n)
            case .connected(let n): return L("Connected · %@", n)
            case .needsPairing(let why): return why
            case .demo: return L("Demo data")
            case .failed(let e): return L("No link · %@", e)
            }
        }

        var stopsRetrying: Bool { if case .needsPairing = self { return true }; return false }
    }

    struct Found: Identifiable, Hashable {
        let name: String
        let endpoint: NWEndpoint
        let pcID: String?          // TXT "id": the first 16 hex digits of the PC's certificate fingerprint
        var id: String { name }
    }

    /// Per connection: the fingerprint of the certificate this socket was shown.
    private final class Peer { var fp: String? }

    private(set) var phase: Phase = .idle
    private(set) var found: [Found] = []
    private(set) var scan: ScanPayload?
    private(set) var history: [ScanPayload] = []
    private(set) var telemetry: Telemetry?
    private(set) var availableChannels: [ChannelInfo] = []
    private(set) var activeChannel: ChannelInfo?
    private(set) var lastMessage: Date?
    private(set) var lastTelemetry: Date?
    private(set) var serverName: String?
    private(set) var controls: ControlsCatalogue?
    private(set) var protocolVersion = 3
    var supportsV4: Bool { phase == .demo || protocolVersion >= 4 }
    private(set) var lastResult: CommandResult?
    /// Only a fresh PC navigation transition increments modeSeq.
    private(set) var modeTab: String?
    private(set) var modeSeq = 0
    /// The mode before the last fresh edge (Android `routePrevious`): on foot <-> in a seat always switches.
    private(set) var routePrevious: String?
    private(set) var navigation = FlightNavigation()
    private(set) var paired: [PairedPC] = PairingStore.load()
    /// The PC this connection logs in to (its pinned fingerprint).
    private(set) var current: PairedPC?
    private var commandID = 0
    private var lastSent = Date.distantPast
    private var loggedIn = false
    /// Set only after a login to a pinned certificate or a verified pairing: a "hello" before that is ignored.
    private var expectHello = false
    /// The code the person typed, used for the next connection only.
    private var pendingCode: String?
    private var pairingInProgress = false
    private var pendingName = "iPad"
    private var pairNonce: (server: String, device: String, key: Data, fp: String)?

    struct PairOutcome: Equatable { let ok: Bool; let text: String }
    /// The entry is shared by Settings and the dedicated pairing sheet, so a failed attempt can be corrected.
    private(set) var codeDraft = ""
    private(set) var addressDraft = ""
    private(set) var pairOutcome: PairOutcome?
    private(set) var pcNotFound = false
    var pairingPending: Bool { pendingCode != nil }

    var hasPairing: Bool { !paired.isEmpty }
    /// A live link to the PC (data path open), used to enable tablet-control buttons.
    var isConnected: Bool { if case .connected = phase { return true }; return false }
    var frozenDemo: Bool { phase == .demo && UserDefaults.standard.bool(forKey: "demoShot") }

    private var browser: NWBrowser?
    private var connection: NWConnection?
    private var peer = Peer()
    private var target: (name: String, endpoint: NWEndpoint)?
    private var retry: DispatchWorkItem?
    private var pairTimeout: DispatchWorkItem?
    private var notFoundTimer: DispatchWorkItem?
    private var reverseTimer: DispatchWorkItem?
    private var demo: DemoFeed?
    private var reverseListener: ReverseListener?
    private var reverseConnected = false
    private weak var reverseSession: ReverseSession?
    private let queue = DispatchQueue(label: "link")

    /// Screenshots only: show given data without a PC.
    func injectForPreview(controls: ControlsCatalogue?, telemetry: Telemetry?, result: CommandResult? = nil,
                          history: [ScanPayload] = []) {
        self.history = history
        self.scan = history.first
        self.controls = controls
        self.telemetry = telemetry
        self.lastTelemetry = telemetry == nil ? nil : Date()
        self.lastResult = result
        self.phase = .connected("GAMING-PC")
    }

    // MARK: lifecycle

    func start() {
        let defaults = UserDefaults.standard
        if defaults.bool(forKey: "demo") || defaults.bool(forKey: "demoTour") || defaults.bool(forKey: "demoShot") {
            startDemo()
            return
        }
        stopDemo()
        browse()
        scheduleReverseFallback()
    }

    func restart() {
        cancelPairing(keepOutcome: false)
        disconnect()
        browser?.cancel()
        browser = nil
        found = []
        if phase.stopsRetrying { phase = .idle }
        start()
    }

    /// The fallback opens only after the device -> PC direction had four seconds, never as a separate UI mode.
    func connectPC() {
        scheduleReverseFallback(immediately: true)
    }

    func appActive(_ active: Bool) {
        if active {
            if phase != .demo { scheduleReverseFallback() }
        } else {
            reverseListener?.stop(); reverseConnected = false; reverseSession = nil
        }
    }

    func settingsClosed() {
        if phase != .demo, !reverseConnected { scheduleReverseFallback() }
    }

    private func armPairTimers() {
        pairTimeout?.cancel(); notFoundTimer?.cancel()
        let notFound = DispatchWorkItem { [weak self] in
            guard let self, self.pendingCode != nil, self.found.isEmpty, self.target == nil else { return }
            self.pcNotFound = true
        }
        let timeout = DispatchWorkItem { [weak self] in
            guard let self, self.pendingCode != nil else { return }
            let why = self.found.isEmpty && self.target == nil
                ? L("PC not found on the network. Enter the address shown in the PC’s Pairing window and press Pair again")
                : L("Could not connect to the PC. Check that SC Signature is running on the PC and that the phone and the PC are on the same Wi-Fi network")
            self.pairFailed(why, pcNotFound: self.found.isEmpty && self.target == nil)
        }
        notFoundTimer = notFound; pairTimeout = timeout
        DispatchQueue.main.asyncAfter(deadline: .now() + 8, execute: notFound)
        DispatchQueue.main.asyncAfter(deadline: .now() + 20, execute: timeout)
        scheduleReverseFallback()
    }

    private func cancelPairing(keepOutcome: Bool) {
        pairTimeout?.cancel(); pairTimeout = nil
        notFoundTimer?.cancel(); notFoundTimer = nil
        pendingCode = nil; pairNonce = nil; pairingInProgress = false
        if !keepOutcome { pairOutcome = nil }
    }

    private func pairFailed(_ why: String, pcNotFound: Bool = false) {
        cancelPairing(keepOutcome: true)
        self.pcNotFound = pcNotFound
        pairOutcome = .init(ok: false, text: why)
        disconnect(); target = nil
        phase = .needsPairing(why)
        reverseListener?.stop(); reverseSession = nil; reverseConnected = false
    }

    private func scheduleReverseFallback(immediately: Bool = false) {
        reverseTimer?.cancel()
        guard phase != .demo, connection == nil || !loggedIn,
              pendingCode != nil || hasPairing else { return }
        let work = DispatchWorkItem { [weak self] in self?.openReverseFallback() }
        reverseTimer = work
        DispatchQueue.main.asyncAfter(deadline: .now() + (immediately ? 0 : 4), execute: work)
    }

    private func openReverseFallback() {
        guard phase != .demo, !loggedIn, pendingCode != nil || hasPairing else { return }
        if reverseListener == nil {
            reverseListener = ReverseListener(admit: { [weak self] _, fp in
                guard let self else { return false }
                return self.pendingCode != nil || self.paired.contains(where: { $0.fp == fp })
            }, onMessage: { [weak self] session, data in
                self?.handleReverse(session, data)
            }, onDisconnect: { [weak self] session in
                guard let self, self.reverseSession === session else { return }
                self.reverseSession = nil; self.reverseConnected = false; self.loggedIn = false
                if self.phase != .demo, !self.phase.stopsRetrying { self.phase = .searching; self.scheduleReverseFallback() }
            })
        }
        if reverseListener?.start() != true, pendingCode != nil {
            pairFailed(L("Could not connect to the PC. Check that SC Signature is running on the PC and that the phone and the PC are on the same Wi-Fi network"))
        }
    }

    // MARK: pairing

    func updateCodeDraft(_ value: String) {
        codeDraft = value.uppercased().prefix(12).description
        if pendingCode == nil { pairOutcome = nil }
    }

    func updateAddressDraft(_ value: String) { addressDraft = value.trimmingCharacters(in: .whitespacesAndNewlines).prefix(64).description }

    /// Pair with the code from the PC window. The address is optional: discovery may still find the PC while the
    /// person types, and after four seconds the PC may instead find this listener.
    @MainActor
    func pair(code: String, with pc: Found? = nil, address: String? = nil) {
        guard let c = Pairing.normalize(code) else {
            phase = .needsPairing(L("That is not a pairing code: 8 letters and digits, as shown on the PC"))
            return
        }
        var chosen = pc
        let typed = address?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        if !typed.isEmpty {
            guard let endpoint = Self.endpoint(typed) else {
                let why = L("Address not understood: %@ — type it as 192.168.1.20 or 192.168.1.20:8765", typed)
                phase = .needsPairing(why); pairOutcome = .init(ok: false, text: why); return
            }
            chosen = Found(name: typed, endpoint: endpoint, pcID: nil)
        }
        if chosen == nil, found.count == 1 { chosen = found.first }
        pendingCode = c
        pairingInProgress = true
        pendingName = UIDevice.current.model
        pairOutcome = nil; pcNotFound = false
        stopDemo()
        target = nil
        disconnect()
        phase = .searching
        armPairTimers()
        if let chosen { connect(name: chosen.name, endpoint: chosen.endpoint) }
        else if browser == nil { browse() }
    }

    func forget(_ pc: PairedPC) {
        paired.removeAll { $0.fp == pc.fp }
        PairingStore.save(paired)
        if current?.fp == pc.fp {
            disconnect()
            current = nil
            phase = .needsPairing(L("Not paired — pair with the PC"))
        }
    }

    private static func endpoint(_ typed: String) -> NWEndpoint? {
        let value = typed.trimmingCharacters(in: .whitespacesAndNewlines)
        let host: String; let portText: String?
        if value.hasPrefix("[") {
            guard let end = value.firstIndex(of: "]") else { return nil }
            host = String(value[value.index(after: value.startIndex)..<end])
            let rest = value[value.index(after: end)...]
            guard rest.isEmpty || rest.first == ":" else { return nil }
            portText = rest.isEmpty ? nil : String(rest.dropFirst())
        } else if value.filter({ $0 == ":" }).count == 1 {
            host = String(value.prefix(while: { $0 != ":" })); portText = String(value.drop { $0 != ":" }.dropFirst())
        } else { host = value; portText = nil }
        guard !host.isEmpty, Self.localHost(host), let port = NWEndpoint.Port(rawValue: UInt16(portText ?? "8765") ?? 0) else { return nil }
        return .hostPort(host: NWEndpoint.Host(host), port: port)
    }

    private static func localHost(_ host: String) -> Bool {
        let h = host.lowercased()
        if h.hasSuffix(".local") || !h.contains(".") { return true }
        let bits = h.split(separator: ".").compactMap { UInt8($0) }
        guard bits.count == 4 else { return h.contains(":") && (h.hasPrefix("fe80:") || h.hasPrefix("fc") || h.hasPrefix("fd")) }
        return bits[0] == 10 || (bits[0] == 192 && bits[1] == 168) || (bits[0] == 172 && (16...31).contains(bits[1]))
    }

    private func pairedMatching(pcID: String?) -> PairedPC? {
        guard let pcID, !pcID.isEmpty else { return nil }
        return paired.first { $0.fp.hasPrefix(pcID) }
    }

    // MARK: demo

    private func startDemo() {
        stopDemo()
        reverseListener?.stop()
        reverseConnected = false
        disconnect()
        browser?.cancel()
        browser = nil
        navigation = FlightNavigation()
        modeTab = nil
        phase = .demo
        history = []
        lastResult = nil
        let sample = Bundle.main.url(forResource: "controls", withExtension: "json")
            .flatMap { try? Data(contentsOf: $0) }.flatMap { try? Wire.decoder.decode(Envelope.self, from: $0) }
        controls = sample?.groups.map { ControlsCatalogue(allowed: false, groups: $0, actionmaps: nil) }
        let feed = DemoFeed()
        let now = Date().timeIntervalSince1970
        history = feed.initialScans.enumerated().map { index, scan in
            var value = scan; value.time = now - Double(index * 4); return value
        }
        scan = history.first
        feed.onScan = { [weak self] s in self?.receive(scan: s) }
        feed.onTelemetry = { [weak self] t in self?.telemetry = t; self?.lastTelemetry = Date(); self?.lastMessage = Date() }
        feed.start()
        demo = feed
    }

    private func stopDemo() {
        if demo != nil {
            history = []; scan = nil; telemetry = nil; controls = nil
            lastMessage = nil; lastTelemetry = nil
        }
        demo?.stop()
        demo = nil
    }

    private func receive(scan s: ScanPayload) {
        scan = s
        history.removeAll { $0.value == s.value && $0.headline == s.headline }
        history.insert(s, at: 0)
        if history.count > 12 { history.removeLast(history.count - 12) }
        lastMessage = Date()
    }

    // MARK: discovery

    private func browse() {
        if !phase.stopsRetrying { phase = .searching }
        let b = NWBrowser(for: .bonjourWithTXTRecord(type: "_scsig._tcp", domain: nil), using: .tcp)
        b.browseResultsChangedHandler = { [weak self] results, _ in
            let list = results.compactMap { r -> Found? in
                guard case let .service(name, _, _, _) = r.endpoint else { return nil }
                var pcID: String?
                if case let .bonjour(txt) = r.metadata { pcID = txt["id"] }
                return Found(name: name, endpoint: r.endpoint, pcID: pcID)
            }.sorted { $0.name < $1.name }
            DispatchQueue.main.async {
                guard let self else { return }
                self.found = list
                if !list.isEmpty { self.pcNotFound = false }
                // A Pair press without an address waits for discovery instead of failing immediately.
                if self.pendingCode != nil, self.connection == nil, self.reverseSession == nil, list.count == 1,
                   let pick = list.first {
                    self.connect(name: pick.name, endpoint: pick.endpoint)
                    return
                }
                // On its own the app joins only a PC it is paired with (by its id), the one used last time first.
                guard self.pendingCode == nil, self.connection == nil, !self.phase.stopsRetrying else { return }
                let last = UserDefaults.standard.string(forKey: "lastServer")
                let mine = list.filter { self.pairedMatching(pcID: $0.pcID) != nil }
                if let pick = mine.first(where: { $0.name == last }) ?? mine.first {
                    self.connect(name: pick.name, endpoint: pick.endpoint)
                } else if !list.isEmpty {
                    self.phase = .needsPairing(L("Not paired — on the PC: Settings → Connection → “Pair a new device…”, then enter the code here"))
                }
            }
        }
        b.stateUpdateHandler = { [weak self] state in
            if case .failed(let e) = state {
                DispatchQueue.main.async { self?.phase = .failed(e.localizedDescription) }
            }
        }
        b.start(queue: queue)
        browser = b
    }

    // MARK: connection

    /// TLS that remembers the certificate it was shown; whether it is the pinned one is decided on `challenge`.
    private func parameters(for peer: Peer) -> NWParameters {
        let tls = NWProtocolTLS.Options()
        let sec = tls.securityProtocolOptions
        sec_protocol_options_set_min_tls_protocol_version(sec, .TLSv12)
        sec_protocol_options_set_verify_block(sec, { _, trust, complete in
            let t = sec_trust_copy_ref(trust).takeRetainedValue()
            if let chain = SecTrustCopyCertificateChain(t) as? [SecCertificate], let leaf = chain.first {
                peer.fp = Pairing.sha256Hex(SecCertificateCopyData(leaf) as Data)
            }
            complete(peer.fp != nil)
        }, queue)
        let params = NWParameters(tls: tls, tcp: NWProtocolTCP.Options())
        let ws = NWProtocolWebSocket.Options()
        ws.maximumMessageSize = 1024 * 1024
        ws.autoReplyPing = true
        params.defaultProtocolStack.applicationProtocols.insert(ws, at: 0)
        return params
    }

    func connect(name: String, endpoint: NWEndpoint) {
        disconnect()
        target = (name, endpoint)
        phase = .connecting(name)
        let p = Peer()
        peer = p
        let c = NWConnection(to: endpoint, using: parameters(for: p))
        c.stateUpdateHandler = { [weak self, weak c] state in
            guard let self, let c, c === self.connection else { return }
            switch state {
            case .ready:
                self.receiveLoop(on: c)
            case .failed(let e), .waiting(let e):
                DispatchQueue.main.async {
                    if self.pendingCode != nil { self.phase = .searching }
                    else if !self.phase.stopsRetrying { self.phase = .failed(e.localizedDescription) }
                }
                self.scheduleRetry()
            default:
                break
            }
        }
        connection = c          // before start: the handlers check that they belong to this connection
        c.start(queue: queue)
        scheduleReverseFallback()
    }

    func disconnect() {
        retry?.cancel()
        retry = nil
        connection?.stateUpdateHandler = nil
        connection?.cancel()
        connection = nil
        loggedIn = false
        expectHello = false
    }

    private func scheduleRetry() {
        connection?.cancel()
        connection = nil
        let work = DispatchWorkItem { [weak self] in
            guard let self, let t = self.target, !self.phase.stopsRetrying else { return }
            self.connect(name: t.name, endpoint: t.endpoint)
        }
        DispatchQueue.main.async {
            self.retry?.cancel()
            self.retry = work
            DispatchQueue.main.asyncAfter(deadline: .now() + 3, execute: work)
        }
    }

    private func sendJSON(_ obj: [String: Any], on c: NWConnection? = nil) {
        guard let body = try? JSONSerialization.data(withJSONObject: obj) else { return }
        if c == nil, reverseConnected {
            _ = reverseSession?.send(body)
            return
        }
        guard let c = c ?? connection else { return }
        let meta = NWProtocolWebSocket.Metadata(opcode: .text)
        let ctx = NWConnection.ContentContext(identifier: "msg", metadata: [meta])
        c.send(content: body, contentContext: ctx, isComplete: true, completion: .contentProcessed { _ in })
    }

    private func sendJSON(_ obj: [String: Any], to session: ReverseSession) {
        guard let body = try? JSONSerialization.data(withJSONObject: obj) else { return }
        _ = session.send(body)
    }

    /// One tap = one command message. Taps closer than 150 ms are dropped here too (the PC drops them anyway).
    func send(action: String, holdMs: Int = 0) {
        if holdMs != 0 {
            guard durationActions.contains(action),
                  controls?.groups.flatMap(\.buttons).contains(where: { $0.action == action && $0.holdable == true }) == true else { return }
        }
        guard (connection != nil || reverseConnected), loggedIn, case .connected = phase else {
            showCommandResult(CommandResult(action: action, ok: false, reason: L("not connected to the PC"), time: Date()))
            return
        }
        let now = Date()
        guard now.timeIntervalSince(lastSent) >= 0.15 else { return }
        lastSent = now
        commandID += 1
        var message: [String: Any] = ["type": "command", "action": action, "id": commandID]
        if holdMs > 0 { message["hold_ms"] = holdMs }
        sendJSON(message)
    }

    /// A settings message from a paired device. The PC publishes `channels` again after applying it.
    func setChannel(_ channel: String) {
        guard (connection != nil || reverseConnected), loggedIn, case .connected = phase else { return }
        guard channel == "auto" || availableChannels.contains(where: { $0.channel == channel }) else { return }
        sendJSON(["type": "set_channel", "channel": channel])
    }

    /// Command feedback is useful for a moment; an old refusal must not look like the current state forever.
    private func showCommandResult(_ result: CommandResult) {
        lastResult = result
        DispatchQueue.main.asyncAfter(deadline: .now() + 6) { [weak self] in
            guard let self, self.lastResult?.time == result.time else { return }
            self.lastResult = nil
        }
    }

    private func receiveLoop(on c: NWConnection) {
        c.receiveMessage { [weak self, weak c] data, _, _, error in
            guard let self, let c else { return }
            // a connection that was already replaced (PC restarted, reconnect) must not touch the new one
            guard c === self.connection else { return }
            if let data, !data.isEmpty { self.handle(data, on: c) }
            if let error {
                DispatchQueue.main.async { if !self.phase.stopsRetrying { self.phase = .failed(error.localizedDescription) } }
                self.scheduleRetry()
                return
            }
            self.receiveLoop(on: c)
        }
    }

    /// On the link queue: the login steps (challenge / paired) need this socket's certificate and the crypto.
    private func handle(_ data: Data, on c: NWConnection) {
        guard let env = try? Wire.decoder.decode(Envelope.self, from: data) else { return }
        handleLogin(env, fingerprint: peer.fp, name: target?.name ?? "PC",
                    send: { self.sendJSON($0, on: c) }, close: { c.cancel() }, reverse: nil)
    }

    private func handleReverse(_ session: ReverseSession, _ data: Data) {
        guard let env = try? Wire.decoder.decode(Envelope.self, from: data) else { return }
        handleLogin(env, fingerprint: session.pcFingerprint, name: "PC", send: { self.sendJSON($0, to: session) },
                    close: { session.close() }, reverse: session)
    }

    /// Shared PC protocol for both TCP directions. `hello` is the only event that marks the UI connected.
    private func handleLogin(_ env: Envelope, fingerprint: String?, name: String,
                             send: @escaping ([String: Any]) -> Void, close: @escaping () -> Void,
                             reverse: ReverseSession?) {
        switch env.type {
        case "challenge":
            challenge(env, fingerprint: fingerprint, name: name, send: send, close: close)
        case "paired":
            pairedReply(env, name: name, close: close)
        case "error":
            close(); refused(env.error ?? "", fingerprint: fingerprint)
        case "hello":
            guard expectHello else { return }
            expectHello = false; loggedIn = true
            DispatchQueue.main.async {
                if let reverse {
                    self.reverseConnected = true; self.reverseSession = reverse
                    self.connection?.cancel(); self.connection = nil
                    self.reverseListener?.close(except: reverse)
                } else if self.reverseSession != nil {
                    self.reverseSession?.close(); self.reverseSession = nil; self.reverseConnected = false
                    self.reverseListener?.stop()
                }
                self.apply(env)
            }
        default:
            guard loggedIn else { return }
            DispatchQueue.main.async { self.apply(env) }
        }
    }

    private func challenge(_ env: Envelope, fingerprint: String?, name: String,
                           send: @escaping ([String: Any]) -> Void, close: @escaping () -> Void) {
        guard let nonce = env.nonce, nonce.range(of: "^[0-9a-f]{32}$", options: .regularExpression) != nil,
              let fp = fingerprint else { close(); return }
        if let pc = paired.first(where: { $0.fp == fp }) {
            DispatchQueue.main.async { self.current = pc }
            expectHello = true
            var hello: [String: Any] = ["type": "hello", "v": 4, "device": pc.device, "token": pc.token]
            if let listener = reverseListener?.fingerprint, listener.count == 64 { hello["listener"] = listener }
            send(hello)
            return
        }
        guard let code = pendingCode else {
            let known = paired.contains { $0.name == name }
            close()
            DispatchQueue.main.async {
                self.phase = .needsPairing(known
                    ? L("PC identity changed for %@ — if you reinstalled SC Signature there, forget it and pair again", name)
                    : L("Not paired with %@ — on the PC: Settings → Connection → “Pair a new device…”, then enter the code here", name))
            }
            return
        }
        let dn = Pairing.randomHex(16)
        let key = Pairing.key(code: code, serverNonce: nonce)
        pairNonce = (nonce, dn, key, fp)
        var pair: [String: Any] = ["type": "pair", "v": 4, "nonce": dn, "name": pendingName,
                                    "proof": Pairing.proof("device", key: key, fp: fp, serverNonce: nonce, deviceNonce: dn)]
        if let listener = reverseListener?.fingerprint, listener.count == 64 { pair["listener"] = listener }
        send(pair)
    }

    private func pairedReply(_ env: Envelope, name: String, close: @escaping () -> Void) {
        guard let p = pairNonce, let device = env.device, let token = env.token, let proof = env.proof,
              proof == Pairing.proof("server", key: p.key, fp: p.fp, serverNonce: p.server, deviceNonce: p.device)
        else {
            close(); DispatchQueue.main.async { self.pairFailed(L("The PC could not prove the code — not paired. Try again")) }
            return
        }
        pendingCode = nil
        pairNonce = nil
        expectHello = true
        let pc = PairedPC(fp: p.fp, name: env.server ?? target?.name ?? name, device: device, token: token, paired: Date())
        DispatchQueue.main.async {
            self.paired.removeAll { $0.fp == pc.fp }
            self.paired.append(pc)
            PairingStore.save(self.paired)
            self.current = pc
        }
    }

    private func refused(_ error: String, fingerprint: String?) {
        let fp = fingerprint
        pendingCode = nil
        DispatchQueue.main.async {
            switch error {
            case "not_paired", "revoked":
                if let fp { self.paired.removeAll { $0.fp == fp }; PairingStore.save(self.paired) }
                let why = error == "revoked" ? L("Removed on the PC — pair again to reconnect")
                                               : L("This PC does not know this device (any more) — pair again")
                if self.pairingInProgress { self.pairFailed(why) } else { self.phase = .needsPairing(why) }
            case "bad_code":
                self.pairFailed(L("Wrong code — check the code on the PC screen and enter it again"))
            case "code_expired":
                self.pairFailed(L("The code is out of date — the PC already shows a new one. Enter it"))
            case "too_many_devices":
                self.pairFailed(L("The PC already has as many devices as it allows — remove one on the PC, then pair again"))
            case "pairing_closed":
                self.pairFailed(L("The Pairing window is not open on the PC — on the PC: Settings → Connection → “Pair a new device…”"))
            default:
                self.pairFailed(L("The PC refused the connection"))
            }
        }
    }

    private func apply(_ env: Envelope) {
        lastMessage = Date()
        switch env.type {
        case "hello":
            protocolVersion = env.v ?? 3
            controls = nil
            telemetry = nil
            lastTelemetry = nil
            navigation = FlightNavigation()
            modeTab = nil
            if !reverseConnected { reverseListener?.stop() }
            serverName = env.server ?? target?.name ?? "PC"
            if let n = target?.name { UserDefaults.standard.set(n, forKey: "lastServer") }
            phase = .connected(serverName ?? "PC")
            if pairingInProgress {
                pairOutcome = .init(ok: true, text: L("Connection established: %@", serverName ?? "PC"))
                pairingInProgress = false
                pairTimeout?.cancel(); notFoundTimer?.cancel()
            }
        case "scan":
            if let h = env.history { history = h }
            if let s = env.scan { scan = s }
        case "status":
            if case .status("unauthenticated") = env.telemetry {
                telemetry = Telemetry(status: "unauthenticated")
            }
        case "telemetry":
            guard case .frame(let frame) = env.telemetry else { return }
            navigation.updateTelemetry(frame)
            telemetry = frame
            if let channel = frame.channel { activeChannel = channel }
            lastTelemetry = Date()
        case "channels":
            if let available = env.available { availableChannels = available }
            if let active = env.active { activeChannel = active }
        case "controls":
            if let g = env.groups {
                controls = ControlsCatalogue(allowed: env.allowed ?? false, groups: g, actionmaps: env.actionmaps)
            }
        case "command_result":
            if env.ok == true { lastResult = nil }
            else if let reason = env.reason {
                showCommandResult(CommandResult(action: env.action ?? "", ok: false, reason: reason, time: Date()))
            }
        case "mode":
            let before = navigation.previousTab
            if let route = navigation.updateMode(env) { routePrevious = before; modeTab = route; modeSeq += 1 }
        default:
            break
        }
    }
}
