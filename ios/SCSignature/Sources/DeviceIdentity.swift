import Foundation
import Security

/// A private, device-local P-256 identity for the temporary reverse TLS listener.
/// iOS has no public "make self-signed certificate" convenience API, so the small DER encoder below
/// builds an ordinary ten-year X.509 certificate around a Keychain key. Nothing is exported or uploaded.
enum DeviceIdentity {
    private static let keyTag = Data("com.minitools.scsignature.device-tls-v2".utf8)
    private static let certLabel = "SC Signature device TLS v2"

    static func loadOrCreate() throws -> (SecIdentity, SecCertificate, String) {
        if let cert = certificate(), let identity = identity(for: cert) {
            return (identity, cert, Pairing.sha256Hex(SecCertificateCopyData(cert) as Data))
        }
        let key = try privateKey()
        guard let publicKey = SecKeyCopyPublicKey(key),
              let publicBytes = SecKeyCopyExternalRepresentation(publicKey, nil) as Data? else {
            throw Error.key
        }
        let tbs = certificateBody(publicKey: publicBytes)
        var signError: Unmanaged<CFError>?
        guard let signature = SecKeyCreateSignature(key, .ecdsaSignatureMessageX962SHA256,
                                                    tbs as CFData, &signError) as Data? else {
            throw signError?.takeRetainedValue() ?? Error.sign
        }
        let algorithm = DER.sequence(DER.oid([1, 2, 840, 10045, 4, 3, 2]))
        let encoded = DER.sequence(tbs, algorithm, DER.bitString(signature))
        guard let cert = SecCertificateCreateWithData(nil, encoded as CFData) else { throw Error.certificate }
        let add: [String: Any] = [kSecClass as String: kSecClassCertificate,
                                  kSecAttrLabel as String: certLabel,
                                  kSecValueRef as String: cert]
        SecItemDelete([kSecClass as String: kSecClassCertificate,
                       kSecAttrLabel as String: certLabel] as CFDictionary)
        guard SecItemAdd(add as CFDictionary, nil) == errSecSuccess,
              let found = certificate(), let id = identity(for: found) else { throw Error.identity }
        return (id, found, Pairing.sha256Hex(SecCertificateCopyData(found) as Data))
    }

    private static func certificate() -> SecCertificate? {
        let q: [String: Any] = [kSecClass as String: kSecClassCertificate,
                                kSecAttrLabel as String: certLabel,
                                kSecReturnRef as String: true]
        var item: CFTypeRef?
        guard SecItemCopyMatching(q as CFDictionary, &item) == errSecSuccess else { return nil }
        return (item as! SecCertificate)
    }

    private static func identity(for cert: SecCertificate) -> SecIdentity? {
        let q: [String: Any] = [kSecClass as String: kSecClassIdentity,
                                kSecReturnRef as String: true,
                                kSecMatchLimit as String: kSecMatchLimitAll]
        var item: CFTypeRef?
        guard SecItemCopyMatching(q as CFDictionary, &item) == errSecSuccess,
              let identities = item as? [SecIdentity] else { return nil }
        let wanted = SecCertificateCopyData(cert) as Data
        return identities.first { identity in
            var found: SecCertificate?
            return SecIdentityCopyCertificate(identity, &found) == errSecSuccess &&
                found.map { SecCertificateCopyData($0) as Data == wanted } == true
        }
    }

    private static func privateKey() throws -> SecKey {
        let q: [String: Any] = [kSecClass as String: kSecClassKey,
                                kSecAttrApplicationTag as String: keyTag,
                                kSecAttrKeyType as String: kSecAttrKeyTypeECSECPrimeRandom,
                                kSecReturnRef as String: true]
        var item: CFTypeRef?
        if SecItemCopyMatching(q as CFDictionary, &item) == errSecSuccess { return (item as! SecKey) }
        let attributes: [String: Any] = [
            kSecAttrKeyType as String: kSecAttrKeyTypeECSECPrimeRandom,
            kSecAttrKeySizeInBits as String: 256,
            kSecPrivateKeyAttrs as String: [kSecAttrIsPermanent as String: true,
                                             kSecAttrApplicationTag as String: keyTag,
                                             kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly]
        ]
        var error: Unmanaged<CFError>?
        guard let key = SecKeyCreateRandomKey(attributes as CFDictionary, &error) else {
            throw error?.takeRetainedValue() ?? Error.key
        }
        return key
    }

    private static func certificateBody(publicKey: Data) -> Data {
        let signature = DER.sequence(DER.oid([1, 2, 840, 10045, 4, 3, 2]))
        let cn = DER.sequence(DER.set(DER.sequence(DER.oid([2, 5, 4, 3]), DER.utf8("SC Signature iOS"))))
        let calendar = Calendar(identifier: .gregorian)
        let from = Date().addingTimeInterval(-86_400)
        let to = calendar.date(byAdding: .year, value: 10, to: Date())!
        let validity = DER.sequence(DER.utcTime(from), DER.utcTime(to))
        let keyAlgorithm = DER.sequence(DER.oid([1, 2, 840, 10045, 2, 1]), DER.oid([1, 2, 840, 10045, 3, 1, 7]))
        let spki = DER.sequence(keyAlgorithm, DER.bitString(publicKey))
        let basic = DER.sequence(DER.oid([2, 5, 29, 19]), DER.octet(DER.sequence()))
        let extensions = DER.context(3, DER.sequence(basic))
        var serial = Data((0..<16).map { _ in UInt8.random(in: 0...255) })
        serial[serial.startIndex] &= 0x7f
        return DER.sequence(DER.context(0, DER.integer(Data([2]))), DER.integer(serial), signature,
                            cn, validity, cn, spki, extensions)
    }

    enum Error: Swift.Error { case key, sign, certificate, identity }
}

private enum DER {
    static func tlv(_ tag: UInt8, _ content: Data) -> Data {
        var out = Data([tag])
        if content.count < 128 { out.append(UInt8(content.count)) }
        else {
            var n = content.count, bytes = [UInt8]()
            while n > 0 { bytes.insert(UInt8(n & 255), at: 0); n >>= 8 }
            out.append(0x80 | UInt8(bytes.count)); out.append(contentsOf: bytes)
        }
        out.append(content); return out
    }
    static func joined(_ values: [Data]) -> Data { values.reduce(into: Data()) { $0.append($1) } }
    static func sequence(_ values: Data...) -> Data { tlv(0x30, joined(values)) }
    static func set(_ values: Data...) -> Data { tlv(0x31, joined(values)) }
    static func integer(_ raw: Data) -> Data {
        var b = raw.drop { $0 == 0 }
        if b.isEmpty { b = Data([0])[...] }
        var d = Data(b); if d.first! & 0x80 != 0 { d.insert(0, at: 0) }
        return tlv(0x02, d)
    }
    static func oid(_ arcs: [Int]) -> Data {
        var out = Data([UInt8(arcs[0] * 40 + arcs[1])])
        for arc in arcs.dropFirst(2) {
            var n = arc, bytes = [UInt8(n & 0x7f)]
            n >>= 7
            while n > 0 { bytes.insert(UInt8(n & 0x7f) | 0x80, at: 0); n >>= 7 }
            out.append(contentsOf: bytes)
        }
        return tlv(0x06, out)
    }
    static func utf8(_ s: String) -> Data { tlv(0x0c, Data(s.utf8)) }
    static func octet(_ d: Data) -> Data { tlv(0x04, d) }
    static func bitString(_ d: Data) -> Data { tlv(0x03, Data([0]) + d) }
    static func context(_ n: UInt8, _ d: Data) -> Data { tlv(0xa0 | n, d) }
    static func utcTime(_ date: Date) -> Data {
        let f = DateFormatter(); f.locale = Locale(identifier: "en_\u{55}\u{53}_POSIX"); f.timeZone = TimeZone(secondsFromGMT: 0)
        f.dateFormat = "yyMMddHHmmss'Z'"
        return tlv(0x17, Data(f.string(from: date).utf8))
    }
}
