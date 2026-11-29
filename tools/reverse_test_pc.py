"""The real PC side of the PC -> device fallback, for the Android unit test (ReverseLinkSmokeTest.kt).

    python tools/reverse_test_pc.py <device port> <code> [seconds]

Opens a pairing window with <code> (as the PC window shows it), connects once to the device listener on
127.0.0.1:<device port> with a throwaway TLS identity, serves for N seconds (default 10), then prints
"devices <n> listener_pinned <0|1>" and exits.
"""
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sc_signature import pairing  # noqa: E402
from sc_signature.reverse import ReverseConnector  # noqa: E402


class Cfg(dict):
    def save(self):
        pass


async def _no_lan_probes(self) -> None:
    return None          # the test connects by address on 127.0.0.1: no UDP probes on the real LAN


def main() -> None:
    ReverseConnector._start_direct_discovery = _no_lan_probes
    port = int(sys.argv[1])
    code = pairing.normalize_code(sys.argv[2])
    seconds = float(sys.argv[3]) if len(sys.argv) > 3 else 10.0
    window = pairing.PairingWindow()
    window.open()
    window.code = code
    cfg = Cfg(lan={"devices": []})
    store = pairing.DeviceStore(cfg)
    connector = ReverseConnector(store, Path(tempfile.mkdtemp(prefix="scsig-test-pc-")),
                                 lambda: {"scan_msg": {"scan": {"value": 6800}, "history": []}, "telemetry": None},
                                 window=window, bonjour=False, network=None, name="TEST-PC")
    if not connector.start():
        print("error", connector.error, flush=True)
        sys.exit(1)
    connector.connect("127.0.0.1", port, "test device")
    end = time.time() + seconds
    while time.time() < end and not connector.client_count:
        time.sleep(0.05)
    time.sleep(0.5)
    rows = store.all()
    print("devices", len(rows), "listener_pinned", int(bool(rows and rows[0].get("reverse_fp"))), flush=True)
    connector.stop()


if __name__ == "__main__":
    main()
