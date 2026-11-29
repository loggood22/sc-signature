"""Write shared/pairing_vectors.json: fixed inputs and the expected key and proofs of pairing (pairing.py).

The Android unit test and the iOS check (tools/ios_pairing_check.swift) compute the same values with
their own crypto libraries, so all three agree byte for byte.

    python tools/make_pairing_vectors.py [--check]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "shared" / "pairing_vectors.json"


def vectors() -> dict:
    from sc_signature import pairing as P
    cases = []
    for typed, fp, sn, dn in (
        ("K7QM-4XRT", "3f" * 32, "00112233445566778899aabbccddeeff", "ffeeddccbbaa99887766554433221100"),
        ("k7qm 4xrt", "3f" * 32, "00112233445566778899aabbccddeeff", "ffeeddccbbaa99887766554433221100"),
        ("0O1IL-ZZZ", "a0" * 32, "0f" * 16, "f0" * 16),
    ):
        code = P.normalize_code(typed)
        key = P.derive_key(code, sn)
        cases.append({"typed": typed, "code": code, "fp": fp, "server_nonce": sn, "device_nonce": dn,
                      "key": key.hex(), "device_proof": P.device_proof(key, fp, sn, dn),
                      "server_proof": P.server_proof(key, fp, sn, dn)})
    return {"_about": "pairing v2 test vectors (docs/PROTOCOL.md); made by tools/make_pairing_vectors.py",
            "iterations": P.PBKDF2_ITERATIONS, "salt_prefix": P.SALT_PREFIX, "alphabet": P.ALPHABET,
            "not_codes": ["", "1234567", "123456789", "UUUU-UUUU", "ABCD-123!"], "cases": cases}


def main(argv=None) -> int:
    text = json.dumps(vectors(), indent=1, sort_keys=True) + "\n"
    if "--check" in (argv or sys.argv[1:]):
        ok = OUT.exists() and OUT.read_text(encoding="utf-8") == text
        print("ok" if ok else "out of date - run tools/make_pairing_vectors.py")
        return 0 if ok else 1
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
