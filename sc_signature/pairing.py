"""Pairing a device with this PC, and the list of paired devices.

The owner opens pairing on the PC; the PC shows an 8-symbol code (a new one every 2 minutes while the
window is open). The device types it once. Both sides then prove they know the code, bound to the PC's
TLS certificate (so a machine in the middle can neither relay nor guess it), and the PC gives the device
a random token. From then on the device logs in with that token over TLS pinned to the same certificate.
The exchange is the same whichever side opened the TCP connection (device -> PC, or PC -> device when
the PC's firewall or a VPN blocks the first): without the code there is no pairing either way.

Spec (also in docs/PROTOCOL.md; the iOS and Android clients implement the same, test vectors in
shared/protocol/pairing_vectors.json):

    code       8 symbols of Crockford base32 (0-9, A-Z without I L O U), shown as XXXX-XXXX
    normalize  upper case, drop spaces and dashes, O->0, I/L->1
    fp         lower-case hex SHA-256 of the PC's certificate (DER)
    K          PBKDF2-HMAC-SHA256(code, salt "scsig-pair-v2:" + server_nonce, 100000 iterations, 32 bytes)
    transcript fp + ":" + server_nonce + ":" + device_nonce
    device     hex HMAC-SHA256(K, "device:" + transcript)
    server     hex HMAC-SHA256(K, "server:" + transcript)

The PC stores only SHA-256 of each token; a copied config.json does not let anyone log in.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
import unicodedata
from typing import Any, Callable, Dict, List, Optional, Tuple

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"   # Crockford base32: no I, L, O, U
CODE_LEN = 8
WINDOW_S = 120.0
MAX_ATTEMPTS = 5
RETIRED_S = 600.0                # how long a replaced code is still recognised as "out of date"
RETIRED_MAX = 3
PBKDF2_ITERATIONS = 100_000
SALT_PREFIX = "scsig-pair-v2:"
MAX_DEVICES = 16
NAME_MAX = 40


def new_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(CODE_LEN))


def show_code(code: str) -> str:
    return f"{code[:4]}-{code[4:]}"


def normalize_code(text: str) -> Optional[str]:
    """What the person typed -> the 8 code symbols, or None if it cannot be a code."""
    t = "".join(ch for ch in str(text).upper() if ch not in " -_\t")
    t = t.replace("O", "0").replace("I", "1").replace("L", "1")
    if len(t) != CODE_LEN or any(ch not in ALPHABET for ch in t):
        return None
    return t


def derive_key(code: str, server_nonce: str) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", code.encode("ascii"), (SALT_PREFIX + server_nonce).encode("ascii"),
                               PBKDF2_ITERATIONS, 32)


def _mac(key: bytes, role: str, fp: str, server_nonce: str, device_nonce: str) -> str:
    msg = f"{role}:{fp}:{server_nonce}:{device_nonce}".encode("ascii")
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def device_proof(key: bytes, fp: str, server_nonce: str, device_nonce: str) -> str:
    return _mac(key, "device", fp, server_nonce, device_nonce)


def server_proof(key: bytes, fp: str, server_nonce: str, device_nonce: str) -> str:
    return _mac(key, "server", fp, server_nonce, device_nonce)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("ascii", "replace")).hexdigest()


def clean_name(name: Any) -> str:
    """A device name for the PC's list: printable, short; never trusted for anything else."""
    s = "".join(ch for ch in str(name or "") if unicodedata.category(ch)[0] in "LNPSZ" and ch not in "\r\n\t")
    s = " ".join(s.split())[:NAME_MAX]
    return s or "device"


def is_hex(s: Any, n: int) -> bool:
    return isinstance(s, str) and len(s) == n and all(c in "0123456789abcdef" for c in s)


class PairingWindow:
    """One code at a time: open for WINDOW_S, MAX_ATTEMPTS wrong tries, closed by the first success.

    The last few codes that ran out (expired / used up by wrong tries / replaced) are remembered for
    RETIRED_S, only to tell the device "this code is out of date, the PC shows a new one" instead of
    "wrong code". A retired code never pairs anything.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self._lock = threading.Lock()
        self.code: Optional[str] = None
        self.deadline = 0.0
        self.attempts_left = 0
        self.closed_reason: Optional[str] = None    # "paired" | "expired" | "too many tries" | "cancelled"
        self.opened_at = 0.0
        self._retired: List[Tuple[str, float]] = []   # (code, when it stopped working)

    def _retire_locked(self) -> None:
        if self.code is not None:
            now = self.clock()
            self._retired = [(c, t) for c, t in self._retired if now - t < RETIRED_S][-(RETIRED_MAX - 1):]
            self._retired.append((self.code, now))

    def open(self) -> str:
        with self._lock:
            self._retire_locked()
            self.code = new_code()
            self.deadline = self.clock() + WINDOW_S
            self.attempts_left = MAX_ATTEMPTS
            self.closed_reason = None
            self.opened_at = self.clock()
            return self.code

    def close(self, reason: str = "cancelled") -> None:
        with self._lock:
            if self.code is not None:
                self.closed_reason = reason
            self.code = None
            self._retired = []

    @property
    def is_open(self) -> bool:
        with self._lock:
            return self._open_locked()

    def _open_locked(self) -> bool:
        if self.code is None:
            return False
        if self.clock() > self.deadline:
            self._retire_locked()
            self.code, self.closed_reason = None, "expired"
            return False
        return True

    def seconds_left(self) -> int:
        with self._lock:
            return max(0, int(self.deadline - self.clock())) if self._open_locked() else 0

    def _retired_codes(self) -> List[str]:
        now = self.clock()
        return [c for c, t in self._retired if now - t < RETIRED_S]

    def verify(self, fp: str, server_nonce: str, device_nonce: str, proof: str) -> Tuple[Optional[bytes], str]:
        """(key, "paired") if the device's proof is right (and the window closes); else (None, why):
        "code_expired" (a code this window showed before; not counted as a try), "bad_code" (one of the
        MAX_ATTEMPTS tries used) or "pairing_closed"."""
        with self._lock:
            code = self.code if self._open_locked() else None
            retired = self._retired_codes()
        good = False
        if code is not None:
            key = derive_key(code, server_nonce)      # ~50 ms, outside the lock
            good = hmac.compare_digest(device_proof(key, fp, server_nonce, device_nonce), str(proof))
            if good:
                with self._lock:
                    if self.code != code:             # closed or reopened meanwhile
                        return None, "pairing_closed"
                    self.code, self.closed_reason = None, "paired"
                    self._retired = []
                    return key, "paired"
        for old in retired:                           # only to name the reason; never accepted
            if hmac.compare_digest(device_proof(derive_key(old, server_nonce), fp, server_nonce, device_nonce),
                                   str(proof)):
                return None, "code_expired"
        if code is None:
            return None, "pairing_closed"
        with self._lock:
            if self.code != code:
                return None, "pairing_closed"
            self.attempts_left -= 1
            if self.attempts_left <= 0:
                self._retire_locked()
                self.code, self.closed_reason = None, "too many tries"
        return None, "bad_code"

    def check(self, fp: str, server_nonce: str, device_nonce: str, proof: str) -> Optional[bytes]:
        """The key if the device's proof is right (and the window closes), else None."""
        return self.verify(fp, server_nonce, device_nonce, proof)[0]


class DeviceStore:
    """Paired devices in config.json under lan.devices: id, name, token hash, paired / last seen times."""

    def __init__(self, cfg) -> None:
        self.cfg = cfg
        self._lock = threading.Lock()

    def _list(self) -> List[Dict[str, Any]]:
        lan = self.cfg["lan"]
        devs = lan.get("devices")
        if not isinstance(devs, list):
            devs = []
            lan["devices"] = devs
        return devs

    def all(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [dict(d) for d in self._list() if isinstance(d, dict)]

    def add(self, name: Any, reverse_fp: Optional[str] = None) -> Dict[str, str]:
        """A new device: returns {"device", "token"}; the token is shown to the device once and never stored."""
        token = secrets.token_hex(32)
        dev_id = secrets.token_hex(8)
        now = time.time()
        with self._lock:
            devs = self._list()
            row = {"id": dev_id, "name": clean_name(name), "token_sha256": token_hash(token),
                   "paired": round(now), "last_seen": round(now)}
            if is_hex(reverse_fp, 64):
                row["reverse_fp"] = reverse_fp
            devs.append(row)
            if len(devs) > MAX_DEVICES:                # the oldest goes; the list never grows without end
                devs.sort(key=lambda d: d.get("last_seen", 0) if isinstance(d, dict) else 0)
                del devs[: len(devs) - MAX_DEVICES]
        self.cfg.save()
        return {"device": dev_id, "token": token}

    def check_reverse(self, dev_id: Any, token: Any, certificate_fp: Any) -> Optional[Dict[str, Any]]:
        """Token login over PC -> device: the token must match, and so must the device listener certificate.

        The device sends its token only after the PC's TLS client certificate matched its own pin, so a
        valid token here comes from the paired device. A row that has no listener pin yet (paired over
        device -> PC, or by 0.5.0 which dropped the pins) gets this certificate pinned now; from then on a
        different listener certificate is refused, as in 0.4.0."""
        if not is_hex(certificate_fp, 64):
            return None
        found = self.check(dev_id, token)
        if found is None:
            return None
        pin = found.get("reverse_fp")
        if is_hex(pin, 64):
            return found if hmac.compare_digest(str(pin), certificate_fp) else None
        return self.pin_listener(found["id"], certificate_fp)

    def pin_listener(self, dev_id: Any, certificate_fp: Any) -> Optional[Dict[str, Any]]:
        """Store the device listener certificate for a device that has just proved itself (code or token)."""
        if not is_hex(certificate_fp, 64):
            return None
        with self._lock:
            for row in self._list():
                if isinstance(row, dict) and row.get("id") == dev_id:
                    if row.get("reverse_fp") == certificate_fp:
                        return dict(row)
                    row["reverse_fp"] = certificate_fp
                    found = dict(row)
                    break
            else:
                return None
        self.cfg.save()
        return found

    def check(self, dev_id: Any, token: Any) -> Optional[Dict[str, Any]]:
        if not is_hex(dev_id, 16) or not is_hex(token, 64):
            return None
        want = token_hash(token)
        with self._lock:
            for d in self._list():
                if isinstance(d, dict) and d.get("id") == dev_id and hmac.compare_digest(str(d.get("token_sha256", "")), want):
                    d["last_seen"] = round(time.time())
                    found = dict(d)
                    break
            else:
                return None
        self.cfg.save()
        return found

    def remove(self, dev_id: str) -> bool:
        with self._lock:
            devs = self._list()
            n = len(devs)
            devs[:] = [d for d in devs if not (isinstance(d, dict) and d.get("id") == dev_id)]
            changed = len(devs) != n
        if changed:
            self.cfg.save()
        return changed

    def remove_all(self) -> None:
        with self._lock:
            self._list().clear()
        self.cfg.save()
