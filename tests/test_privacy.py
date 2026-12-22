"""Privacy by proof: no internet access in the code that ships, and none at run time (docs/PRIVACY.md).

Static: the PC client, the iPad/iPhone app and the Android app contain no web addresses, no HTTP
clients and no analytics; the Android app cannot fall back to clear text or cloud backups.
Run time: tools/network_audit.py records every socket the client opens (Python audit hooks plus the
OS's socket list) and fails on anything outside this machine and its LAN.
"""
import inspect
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PC = [p for p in (ROOT / "sc_signature").rglob("*.py") if "gen" not in p.relative_to(ROOT / "sc_signature").parts]
IOS = list((ROOT / "ios" / "SCSignature" / "Sources").rglob("*.swift"))
ANDROID = list((ROOT / "android" / "app" / "src" / "main").rglob("*.kt"))

URL = re.compile(r"\b(?:https?|ftp)://", re.IGNORECASE)
# web addresses that may appear in comments / docstrings only (sources of data, never contacted)
ALLOWED_URLS = ()


def code_lines(path: Path):
    """Lines that are code, without comments (# for Python, // for Swift/Kotlin); docstrings kept out too."""
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix == ".py":
        text = re.sub(r'"""[\s\S]*?"""', "", text)
        for line in text.splitlines():
            yield line.split("#", 1)[0] if not line.lstrip().startswith(("'", '"')) else line
    else:
        text = re.sub(r"/\*[\s\S]*?\*/", "", text)
        for line in text.splitlines():
            yield line.split("//", 1)[0] if "://" not in line else re.sub(r"(?<!:)//.*$", "", line)


def test_pc_client_has_no_internet_code():
    banned = re.compile(r"\b(import|from)\s+(requests|httpx|aiohttp|urllib3|urllib\.request|http\.client|ftplib|smtplib|"
                        r"telnetlib|xmlrpc|webbrowser|sentry_sdk|posthog|mixpanel|segment)\b")
    client = re.compile(r"websockets\.(asyncio\.)?client|async\s+with\s+connect\s*\(|"
                        r"create_connection\s*\(|urlopen|socket\.connect")
    hits = []
    lan_client_hits = []
    reverse_path = ROOT / "sc_signature" / "reverse.py"
    for p in PC:
        for i, line in enumerate(code_lines(p), 1):
            if banned.search(line) or client.search(line) or URL.search(line):
                # The sole outbound client is the device-in-LAN connector.  Permit only its import and
                # call, rather than exempting its whole module from the privacy scan.
                lan_client_line = p == reverse_path and (
                    "from websockets.asyncio.client import connect" in line or
                    "async with connect(" in line
                )
                if lan_client_line and not banned.search(line) and not URL.search(line):
                    lan_client_hits.append(line.strip())
                    continue
                hits.append(f"{p.relative_to(ROOT)}:{i}: {line.strip()}")
    assert hits == []
    assert lan_client_hits == ["from websockets.asyncio.client import connect",
                               "async with connect(uri, ssl=self._ctx, open_timeout=5, close_timeout=2,"]
    from sc_signature.reverse import ReverseConnector, _host_allowed
    connect_source = inspect.getsource(ReverseConnector._connect)
    assert connect_source.index("if not _host_allowed(target.host, self.network)") < \
        connect_source.index("from websockets.asyncio.client import connect")
    assert _host_allowed("127.0.0.1", []) and _host_allowed("192.168.1.44", [])
    assert not _host_allowed("8.8.8.8", []) and not _host_allowed("example.com", [])


def test_outbound_device_connection_rejects_public_address():
    from sc_signature.reverse import ReverseConnector

    scheduled = []

    class Loop:
        @staticmethod
        def is_closed():
            return False

        @staticmethod
        def call_soon_threadsafe(callback, target):
            scheduled.append((callback, target))

    connector = ReverseConnector.__new__(ReverseConnector)
    connector.network = []
    connector._loop = Loop()
    connector._schedule = lambda target: None

    assert not connector.connect("8.8.8.8", 8765)
    assert not connector.connect("example.com", 8765)
    assert scheduled == []
    assert connector.connect("192.168.1.44", 8765)
    assert scheduled[0][1].host == "192.168.1.44"


def test_only_connect_is_the_route_lookup_and_grpc_is_local():
    """socket.connect appears once: a UDP route lookup asks the OS for the default interface (no packet)."""
    src = (ROOT / "sc_signature" / "lanserver.py").read_text()
    assert src.count(".connect(") == 1 and 's.connect(("10.255.255.255", 1))' in src and "SOCK_DGRAM" in src
    from sc_signature.telemetry import DEFAULT_ADDRESS, loopback_only
    assert DEFAULT_ADDRESS.startswith("127.0.0.1:")
    for bad in ("8.8.8.8:2942", "example.com:2942", "192.168.1.5:2942", "0.0.0.0:2942", "garbage"):
        assert loopback_only(bad) == DEFAULT_ADDRESS
    assert loopback_only("127.0.0.1:50051") == "127.0.0.1:50051"


def test_pc_requirements_are_offline_libraries():
    allowed = {"mss", "pillow", "numpy", "websockets", "zeroconf", "pytesseract", "grpcio", "protobuf", "pystray",
               "psutil", "cryptography", "winrt-runtime", "winrt-windows.foundation",
               "winrt-windows.foundation.collections", "winrt-windows.globalization",
               "winrt-windows.graphics.imaging", "winrt-windows.media.ocr", "winrt-windows.storage.streams",
               "winrt-windows.data.xml.dom", "winrt-windows.ui.notifications"}
    names = set()
    for line in (ROOT / "requirements.txt").read_text().splitlines():
        line = line.split("#")[0].strip()
        if line:
            names.add(re.split(r"[<>=;\s\[]", line, maxsplit=1)[0].lower())
    assert names <= allowed, names - allowed


def test_ios_app_has_no_internet_code():
    banned = re.compile(r"URLSession|URLRequest|WKWebView|SFSafariViewController|openURL|UIApplication\.shared\.open|"
                        r"import (Firebase|FirebaseAnalytics|Sentry|Amplitude|Mixpanel|AppsFlyer)")
    hits = []
    for p in IOS:
        for i, line in enumerate(code_lines(p), 1):
            if banned.search(line) or URL.search(line) or "ws://" in line:
                hits.append(f"{p.relative_to(ROOT)}:{i}: {line.strip()}")
    assert hits == []
    plist = (ROOT / "ios" / "SCSignature" / "Info.plist").read_text()
    assert "NSAppTransportSecurity" not in plist and "NSAllowsArbitraryLoads" not in plist
    manifest = (ROOT / "ios" / "SCSignature" / "PrivacyInfo.xcprivacy").read_text()
    assert "<key>NSPrivacyTracking</key>\n\t<false/>" in manifest and "<key>NSPrivacyCollectedDataTypes</key>\n\t<array/>" in manifest


def test_android_app_has_no_internet_code():
    hits = []
    for p in ANDROID:
        for i, line in enumerate(code_lines(p), 1):
            if URL.search(line) or "ws://" in line or re.search(r"import (com\.google\.firebase|io\.sentry|com\.amplitude)", line):
                hits.append(f"{p.relative_to(ROOT)}:{i}: {line.strip()}")
    assert hits == []
    man = (ROOT / "android" / "app" / "src" / "main" / "AndroidManifest.xml").read_text()
    assert 'android:usesCleartextTraffic="false"' in man and 'android:allowBackup="false"' in man
    gradle = (ROOT / "android" / "app" / "build.gradle.kts").read_text()
    deps = set(re.findall(r'implementation\("([^:"]+):', gradle))
    assert deps <= {"androidx.compose.ui", "androidx.compose.foundation", "androidx.compose.material3",
                    "androidx.compose.material", "androidx.activity", "androidx.core", "org.jetbrains.kotlinx",
                    "com.squareup.okhttp3", "com.google.zxing"}, deps


def test_diagnostic_files_are_opt_in_on_pc_and_android():
    config = (ROOT / "sc_signature" / "config.py").read_text(encoding="utf-8")
    app = (ROOT / "sc_signature" / "app.py").read_text(encoding="utf-8")
    android_state = (ROOT / "android" / "app" / "src" / "main" / "java" / "com" / "minitools" /
                     "scsignature" / "AppState.kt").read_text(encoding="utf-8")
    android_log = android_state.replace(" ", "")
    assert '"help_improve": False' in config
    assert 'journal.enabled = bool((cfg.get("diagnostics") or {}).get("help_improve", False))' in app
    assert 'prefs.getBoolean("helpImproveEnabled",false)' in android_log
    assert 'if(helpImproveEnabled)Log.i' in android_log


def test_at_run_time_nothing_leaves_the_lan(tmp_path):
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "network_audit.py"), "3", "--json", str(tmp_path / "a.json")],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "OK: nothing outside" in r.stdout


def test_telemetry_auth_never_reaches_tablet_or_log():
    """Only local gRPC metadata may carry the credential, even on transport failure."""
    import json
    from sc_signature import telemetry as tm
    from sc_signature.hub import Hub
    from sc_signature.control import Controller

    from unittest.mock import Mock, patch
    import sc.game.telemetry.v1 as v1

    marker = "synthetic-auth-marker"
    state = tm.TelemetryState()
    source = tm.GrpcSource(tm.DEFAULT_ADDRESS, state, passphrase=lambda: marker)
    owner = Hub.__new__(Hub)
    owner._tsource = source
    profile = ROOT / "tests" / "fixtures" / "synthetic_actionmaps.xml"
    control = Controller({"control": {"allow": True, "actionmaps": str(profile)}}, None, lambda: True)
    control.game_actions = {"v_lights": False}
    control.trigger_game_action = owner._trigger_game_action
    transport, api = Mock(), Mock()
    stub = api.GameTelemetryServiceStub.return_value
    failure = RuntimeError("sensitive transport detail: " + marker)
    failure.code = Mock()
    failure.code.return_value.name = "UNAUTHENTICATED"
    stub.TriggerGameAction.side_effect = failure
    with patch.dict(sys.modules, {"grpc": transport}), patch.object(v1, "api_pb2_grpc", api, create=True):
        assert owner._trigger_game_action("v_lights", 1) == (False, "HOLD_NOT_ALLOWED")
        assert control.handle("v_lights") == (False, "UNAUTHENTICATED")
        stub.TriggerGameAction.assert_called_once()
        args, kwargs = stub.TriggerGameAction.call_args
        assert args[0].action_name == "v_lights" and not args[0].HasField("hold_ms")
        assert kwargs["metadata"] == [("authorization", "Bearer " + marker)]
    state.set_status("unauthenticated", source.address)
    payload = json.dumps([state.snapshot(), control.catalogue(), list(control.log)])
    assert marker not in payload and "authorization" not in payload and "Bearer" not in payload
    for sample in (ROOT / "shared" / "protocol").glob("*.json"):
        assert not re.search(r"passphrase|authorization|Bearer ", sample.read_text(), re.I)
