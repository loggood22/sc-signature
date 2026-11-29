#!/bin/sh
# The iOS app's pairing crypto (ios/SCSignature/Sources/Pairing.swift) against shared/pairing_vectors.json,
# compiled for this Mac with swiftc (no simulator needed). Exit 0 = the same numbers as the PC and Android.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
cat > "$TMP/main.swift" <<'SWIFT'
import Foundation
let url = URL(fileURLWithPath: CommandLine.arguments[1])
let v = try! JSONSerialization.jsonObject(with: Data(contentsOf: url)) as! [String: Any]
var bad = 0
for c in v["cases"] as! [[String: String]] {
    guard let code = Pairing.normalize(c["typed"]!), code == c["code"] else { print("normalize", c["typed"]!); bad += 1; continue }
    let key = Pairing.key(code: code, serverNonce: c["server_nonce"]!)
    if Pairing.hex(key) != c["key"] { print("key", code); bad += 1 }
    if Pairing.proof("device", key: key, fp: c["fp"]!, serverNonce: c["server_nonce"]!, deviceNonce: c["device_nonce"]!) != c["device_proof"] { print("device proof", code); bad += 1 }
    if Pairing.proof("server", key: key, fp: c["fp"]!, serverNonce: c["server_nonce"]!, deviceNonce: c["device_nonce"]!) != c["server_proof"] { print("server proof", code); bad += 1 }
}
for s in v["not_codes"] as! [String] where Pairing.normalize(s) != nil { print("accepted a non-code", s); bad += 1 }
let pc = String(repeating: "11", count: 32), device = String(repeating: "22", count: 32)
let nonce = String(repeating: "33", count: 16)
if let code = Pairing.comparisonCode(pcFP: pc, deviceFP: device, nonce: nonce), code == "446134",
   let key = Pairing.reverseKey(code: code, nonce: nonce) {
    if Pairing.hex(key) != "367f6a5b59e0de5e35f559c88ebaee2fb00c1d2785b902b4f2aeda6a8afd17ef" { bad += 1 }
    if Pairing.reverseProof("pc", key: key, pcFP: pc, deviceFP: device, nonce: nonce) !=
        "f78d79f560314243cece4131675fd8f9125ef4741042349fced4742245669043" { bad += 1 }
} else { print("reverse comparison"); bad += 1 }
print(bad == 0 ? "iOS pairing: all vectors match" : "iOS pairing: \(bad) mismatches")
exit(bad == 0 ? 0 : 1)
SWIFT
swiftc -O -o "$TMP/check" "$ROOT/ios/SCSignature/Sources/Pairing.swift" "$TMP/main.swift"
"$TMP/check" "$ROOT/shared/pairing_vectors.json"
