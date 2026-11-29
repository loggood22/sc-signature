"""A real device-link server for the apps' own tests: 127.0.0.1, a throwaway TLS identity, pairing open
with a known code. Prints "<port> <fingerprint>" and serves for N seconds (default 30).

    python tools/pairing_test_server.py [seconds] [code]
Used by android/app/src/test/.../LinkSmokeTest.kt (when SCSIG_PYTHON is set) and for the iOS check.
"""
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sc_signature import pairing  # noqa: E402
from sc_signature.lanserver import LanServer  # noqa: E402


class Cfg(dict):
    def save(self):
        pass


def main() -> None:
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 30.0
    code = pairing.normalize_code(sys.argv[2]) if len(sys.argv) > 2 else "K7QM4XRT"
    window = pairing.PairingWindow()
    window.open()
    window.code = code
    srv = LanServer("127.0.0.1", 0, pairing.DeviceStore(Cfg(lan={"devices": []})), window,
                    lambda: {"scan_msg": {"scan": {"value": 6800}, "history": []}, "telemetry": None},
                    Path(tempfile.mkdtemp(prefix="scsig-test-tls-")), bonjour=False)
    if not srv.start():
        print("error", srv.error, flush=True)
        sys.exit(1)
    print(srv.port, srv.fingerprint, flush=True)
    time.sleep(seconds)
    srv.stop()


if __name__ == "__main__":
    main()
