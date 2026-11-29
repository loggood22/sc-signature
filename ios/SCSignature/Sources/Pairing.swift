import CommonCrypto
import CryptoKit
import Foundation
import Security

/// Pairing with a PC (docs/PROTOCOL.md "Connection"; the PC side is sc_signature/pairing.py).
/// The same numbers as shared/pairing_vectors.json (checked by tools/ios_pairing_check.sh).
enum Pairing {
    static let alphabet = Array("0123456789ABCDEFGHJKMNPQRSTVWXYZ")
    static let iterations: UInt32 = 100_000
    static let saltPrefix = "scsig-pair-v2:"

    /// What the person typed -> the 8 code symbols, or nil.
    static func normalize(_ typed: String) -> String? {
        var s = typed.uppercased().filter { !" -_\t".contains($0) }
        s = s.replacingOccurrences(of: "O", with: "0").replacingOccurrences(of: "I", with: "1")
            .replacingOccurrences(of: "L", with: "1")
        guard s.count == 8, s.allSatisfy({ alphabet.contains($0) }) else { return nil }
        return s
    }

    static func hex(_ d: some Sequence<UInt8>) -> String { d.map { String(format: "%02x", $0) }.joined() }

    static func sha256Hex(_ d: Data) -> String { hex(SHA256.hash(data: d)) }

    static func randomHex(_ bytes: Int) -> String {
        var b = [UInt8](repeating: 0, count: bytes)
        _ = SecRandomCopyBytes(kSecRandomDefault, bytes, &b)
        return hex(b)
    }

    static func key(code: String, serverNonce: String) -> Data {
        let password = Array(code.utf8).map { Int8(bitPattern: $0) }
        let salt = Array((saltPrefix + serverNonce).utf8)
        var out = [UInt8](repeating: 0, count: 32)
        _ = CCKeyDerivationPBKDF(CCPBKDFAlgorithm(kCCPBKDF2), password, password.count, salt, salt.count,
                                 CCPseudoRandomAlgorithm(kCCPRFHmacAlgSHA256), iterations, &out, out.count)
        return Data(out)
    }

    static func proof(_ role: String, key: Data, fp: String, serverNonce: String, deviceNonce: String) -> String {
        let msg = Data("\(role):\(fp):\(serverNonce):\(deviceNonce)".utf8)
        return hex(HMAC<SHA256>.authenticationCode(for: msg, using: SymmetricKey(data: key)))
    }

    static func comparisonCode(pcFP: String, deviceFP: String, nonce: String) -> String? {
        guard pcFP.range(of: "^[0-9a-f]{64}$", options: .regularExpression) != nil,
              deviceFP.range(of: "^[0-9a-f]{64}$", options: .regularExpression) != nil,
              nonce.range(of: "^[0-9a-f]{32}$", options: .regularExpression) != nil else { return nil }
        let digest = SHA256.hash(data: Data("scsig-compare-v2:\(pcFP):\(deviceFP):\(nonce)".utf8))
        let n = digest.prefix(8).reduce(UInt64(0)) { ($0 << 8) | UInt64($1) } % 1_000_000
        return String(format: "%06llu", n)
    }

    static func reverseKey(code: String, nonce: String) -> Data? {
        guard code.range(of: "^[0-9]{6}$", options: .regularExpression) != nil else { return nil }
        let password = Array(code.utf8).map { Int8(bitPattern: $0) }
        let salt = Array(("scsig-reverse-v2:" + nonce).utf8)
        var out = [UInt8](repeating: 0, count: 32)
        let status = CCKeyDerivationPBKDF(CCPBKDFAlgorithm(kCCPBKDF2), password, password.count, salt, salt.count,
                                         CCPseudoRandomAlgorithm(kCCPRFHmacAlgSHA256), iterations, &out, out.count)
        return status == kCCSuccess ? Data(out) : nil
    }

    static func reverseProof(_ role: String, key: Data, pcFP: String, deviceFP: String, nonce: String) -> String {
        let msg = Data("\(role):\(pcFP):\(deviceFP):\(nonce)".utf8)
        return hex(HMAC<SHA256>.authenticationCode(for: msg, using: SymmetricKey(data: key)))
    }

    /// "3f3f 3f3f 3f3f 3f3f": the PC id the pairing window shows, to compare by eye.
    static func shortID(_ fp: String) -> String {
        let s = Array(fp.prefix(16))
        return stride(from: 0, to: s.count, by: 4).map { String(s[$0..<min($0 + 4, s.count)]) }.joined(separator: " ")
    }
}

/// One PC this device is paired with: the certificate it is pinned to and the token it logs in with.
struct PairedPC: Codable, Identifiable, Hashable {
    var fp: String
    var name: String
    var device: String
    var token: String
    var paired: Date
    var id: String { fp }
}

/// Pairings live in the Keychain (this device only, not in backups); nothing else of them is stored.
enum PairingStore {
    private static let service = "com.minitools.scsignature.pairing"
    private static let account = "pcs"

    static func load() -> [PairedPC] {
        let q: [String: Any] = [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: service,
                                kSecAttrAccount as String: account, kSecReturnData as String: true]
        var out: CFTypeRef?
        guard SecItemCopyMatching(q as CFDictionary, &out) == errSecSuccess, let d = out as? Data,
              let list = try? JSONDecoder().decode([PairedPC].self, from: d) else { return [] }
        return list
    }

    static func save(_ list: [PairedPC]) {
        let base: [String: Any] = [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: service,
                                   kSecAttrAccount as String: account]
        SecItemDelete(base as CFDictionary)
        guard !list.isEmpty, let d = try? JSONEncoder().encode(list) else { return }
        var add = base
        add[kSecValueData as String] = d
        add[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        SecItemAdd(add as CFDictionary, nil)
    }
}
