"""The device link: TLS, pairing by code, token login, refusals, lockout, message checks."""
import asyncio
import ipaddress
import json
import socket
import ssl
import sys
import urllib.error
import urllib.request
from types import ModuleType, SimpleNamespace

import pytest

from sc_signature import netguard, pairing
from sc_signature.lanserver import (LanServer, Lockout, RateLimit, bind_allowed, local_addresses, local_networks,
                                    parse_command, parse_set_channel, peer_allowed)

from lanclient import login, open_ws, pair, tls_context


class Cfg(dict):
    saves = 0

    def save(self):
        Cfg.saves += 1


@pytest.fixture
def server(tmp_path):
    cfg = Cfg(lan={"devices": []})
    snap = {"scan_msg": {"scan": {"value": 10755, "headline": "Gold \u00d73"}, "history": []}, "telemetry": None}
    srv = LanServer("127.0.0.1", 0, pairing.DeviceStore(cfg), pairing.PairingWindow(), lambda: snap,
                    tmp_path / "tls", bonjour=False, logging_enabled=True)
    assert srv.start(), srv.error
    srv.cfg = cfg
    yield srv
    srv.stop()


def run(coro):
    return asyncio.run(coro)


def test_link_log_is_off_until_explicitly_enabled(tmp_path):
    from sc_signature.lanserver import LinkLog
    path = tmp_path / "logs" / "link.log"
    log = LinkLog(path)
    log.write("nothing should be persisted")
    assert not path.exists()
    log.enabled = True
    log.write("now opted in")
    assert "now opted in" in path.read_text(encoding="utf-8")


def https_get(port, path, headers=None):
    req = urllib.request.Request(f"https://127.0.0.1:{port}{path}", headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=3, context=tls_context()) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


# ------------------------------------------------------------------ addresses

def test_peer_filter():
    assert peer_allowed("192.168.1.20") and peer_allowed("10.0.0.5") and peer_allowed("127.0.0.1")
    assert peer_allowed("fe80::1") and not peer_allowed("8.8.8.8") and not peer_allowed("2001:4860::1")
    net = ipaddress.ip_network("192.168.1.0/24")
    assert peer_allowed("192.168.1.77", net) and not peer_allowed("192.168.7.7", net) and not peer_allowed("10.0.0.5", net)
    assert not peer_allowed("not an address") and not peer_allowed("224.0.0.251")


def test_listens_on_all_ipv4_adapters_but_not_public_addresses(tmp_path):
    assert bind_allowed("0.0.0.0") and not bind_allowed("::") and not bind_allowed("8.8.8.8")
    assert bind_allowed("192.168.1.20") and bind_allowed("127.0.0.1")
    srv = LanServer("8.8.8.8", 0, pairing.DeviceStore(Cfg(lan={})), pairing.PairingWindow(), lambda: {},
                    tmp_path / "tls", bonjour=False)
    assert not srv.start() and "refusing" in srv.error


def test_bonjour_addresses_are_physical_lan_and_windows_hotspot_only(monkeypatch):
    def adapter(address, netmask):
        return SimpleNamespace(family=socket.AF_INET, address=address, netmask=netmask)

    psutil = SimpleNamespace(net_if_addrs=lambda: {
        "Wi-Fi": [adapter("192.168.1.20", "255.255.255.0")],
        "Local Area Connection* 10": [adapter("192.168.137.1", "255.255.255.0")],
        "Loopback": [adapter("127.0.0.1", "255.0.0.0")],
        "Ethernet 2": [adapter("10.0.0.7", "255.255.255.0")],          # cable pulled: adapter down
        "Ethernet 3": [adapter("169.254.12.3", "255.255.0.0")],        # Windows "no network" address
        "vEthernet (WSL)": [adapter("172.29.64.1", "255.255.240.0")],  # active, but not reachable by phone
        "VPN": [adapter("10.44.0.2", "255.255.255.0")],                # active, but not reachable by phone
    }, net_if_stats=lambda: {"Ethernet 2": SimpleNamespace(isup=False)})
    monkeypatch.setitem(sys.modules, "psutil", psutil)
    import sc_signature.lanserver as lanserver
    monkeypatch.setattr(lanserver, "lan_address", lambda: "192.168.1.20")
    # The default route and Mobile Hotspot are advertised. Other real/virtual adapters are not.
    assert local_addresses() == ["192.168.1.20", "192.168.137.1"]
    networks = local_networks()
    assert peer_allowed("192.168.1.44", networks)
    assert peer_allowed("192.168.137.25", networks)
    assert not peer_allowed("192.168.50.2", networks)


def test_vpn_default_route_does_not_replace_wifi_address(monkeypatch):
    def adapter(address, netmask="255.255.255.0"):
        return SimpleNamespace(family=socket.AF_INET, address=address, netmask=netmask)

    psutil = SimpleNamespace(net_if_addrs=lambda: {
        "Wi-Fi": [adapter("192.168.50.23")],
        "NordLynx": [adapter("10.44.0.2")],
        "vEthernet (WSL)": [adapter("172.29.64.1", "255.255.240.0")],
    }, net_if_stats=lambda: {
        "Wi-Fi": SimpleNamespace(isup=True),
        "NordLynx": SimpleNamespace(isup=True),
        "vEthernet (WSL)": SimpleNamespace(isup=True),
    })
    monkeypatch.setitem(sys.modules, "psutil", psutil)
    import sc_signature.lanserver as lanserver
    monkeypatch.setattr(lanserver, "lan_address", lambda: "10.44.0.2")  # VPN owns the default route
    assert local_addresses() == ["192.168.50.23"]


def test_bonjour_scopes_each_address_to_its_own_interface(monkeypatch, tmp_path):
    infos, responders = [], []

    class FakeInfo:
        def __init__(self, *args, **kwargs):
            self.addresses = kwargs["addresses"]
            infos.append(self)

    class FakeZeroconf:
        def __init__(self, **kwargs):
            self.interfaces = kwargs.get("interfaces")
            self.closed = False
            responders.append(self)

        async def async_register_service(self, info, allow_name_change):
            self.info = info

        async def async_unregister_service(self, info):
            assert info is self.info

        async def async_close(self):
            self.closed = True

    zc_module = ModuleType("zeroconf")
    zc_module.IPVersion = SimpleNamespace(V4Only=object())
    zc_module.ServiceInfo = FakeInfo
    async_module = ModuleType("zeroconf.asyncio")
    async_module.AsyncZeroconf = FakeZeroconf
    monkeypatch.setitem(sys.modules, "zeroconf", zc_module)
    monkeypatch.setitem(sys.modules, "zeroconf.asyncio", async_module)

    srv = LanServer("127.0.0.1", 8765, None, None, lambda: {}, tmp_path, bonjour=True, name="Flight PC")
    srv.addresses = ["192.168.1.20", "192.168.137.1"]
    srv.fingerprint = "abcd1234"
    run(srv._register())
    assert [[socket.inet_ntoa(raw) for raw in info.addresses] for info in infos] == [
        ["192.168.1.20"], ["192.168.137.1"]]
    assert [zc.interfaces for zc in responders] == [["192.168.1.20"], ["192.168.137.1"]]
    run(srv._unregister())
    assert all(zc.closed for zc in responders)


def test_bonjour_loopback_fallback_never_uses_all_interfaces(monkeypatch, tmp_path):
    responders = []

    class FakeInfo:
        def __init__(self, *args, **kwargs):
            pass

    class FakeZeroconf:
        def __init__(self, **kwargs):
            responders.append(kwargs)

        async def async_register_service(self, info, allow_name_change):
            pass

        async def async_unregister_service(self, info):
            pass

        async def async_close(self):
            pass

    zc_module = ModuleType("zeroconf")
    zc_module.IPVersion = SimpleNamespace(V4Only=object())
    zc_module.ServiceInfo = FakeInfo
    async_module = ModuleType("zeroconf.asyncio")
    async_module.AsyncZeroconf = FakeZeroconf
    monkeypatch.setitem(sys.modules, "zeroconf", zc_module)
    monkeypatch.setitem(sys.modules, "zeroconf.asyncio", async_module)

    srv = LanServer("127.0.0.1", 8765, None, None, lambda: {}, tmp_path, bonjour=True)
    srv.addresses = []
    srv.fingerprint = "abcd1234"
    run(srv._register())
    assert responders[0]["interfaces"] == ["127.0.0.1"]
    run(srv._unregister())


# ------------------------------------------------------------------ transport

def test_plain_websocket_and_http_get_nothing(server):
    from websockets.asyncio.client import connect

    async def plain():
        with pytest.raises(Exception):
            async with connect(f"ws://127.0.0.1:{server.port}/ws", open_timeout=3):
                pass
    run(plain())
    assert https_get(server.port, "/") == 426                # no web page any more
    assert https_get(server.port, "/config.json") == 404
    assert https_get(server.port, "/../config.json") == 404


def test_browsers_are_refused(server):
    """A web page (any Origin) must not reach the PC: cross-site WebSocket is how pages attack LAN services."""
    async def go():
        with pytest.raises(Exception) as e:
            await open_ws(server.port, origin="http://evil.example")
        assert "403" in str(e.value)
    run(go())


def test_tls_is_modern(server):
    ctx = tls_context()
    ctx.maximum_version = ssl.TLSVersion.TLSv1_1
    ctx.minimum_version = ssl.TLSVersion.TLSv1

    async def go():
        with pytest.raises(Exception):
            from websockets.asyncio.client import connect
            async with connect(f"wss://127.0.0.1:{server.port}/ws", ssl=ctx, open_timeout=3):
                pass
    run(go())


# ------------------------------------------------------------------ pairing and login

def test_no_pairing_no_data(server):
    async def go():
        ws, err = await login(server.port, "ab" * 8, "cd" * 32)
        assert ws is None and err == {"type": "error", "error": "not_paired"}
        ws = await open_ws(server.port)
        assert json.loads(await ws.recv())["type"] == "challenge"
        await ws.send(json.dumps({"type": "command", "action": "v_lights"}))   # a command instead of a login
        assert json.loads(await ws.recv())["error"] == "hello_expected"
        await ws.close()
    run(go())


def test_public_network_accepts_connection_but_not_unpaired_device(server, monkeypatch):
    monkeypatch.setattr(netguard, "network_category", lambda host: "Public")
    assert netguard.public_network_refusal("192.168.1.20") is None

    async def go():
        ws, err = await login(server.port, "ab" * 8, "cd" * 32)
        assert ws is None and err == {"type": "error", "error": "not_paired"}
    run(go())


def test_pairing_must_be_open(server):
    async def go():
        ws, err = await pair(server.port, "ABCD1234")
        assert ws is None and err["error"] == "pairing_closed"
    run(go())
    stats = server.connection_stats()
    assert stats["tcp_total"] >= 1
    assert stats["tcp_last_60s"] >= 1
    assert stats["refused"]["pairing_closed"] == 1
    assert stats["successful"] == 0


def test_pair_then_token_login(server):
    code = server.window.open()

    async def go():
        ws, paired = await pair(server.port, pairing.show_code(code).lower())   # typed in lower case with the dash
        assert ws is not None and len(paired["token"]) == 64
        hello = json.loads(await ws.recv())
        scan = json.loads(await ws.recv())
        assert hello["type"] == "hello" and hello["device"] == paired["device"] and scan["scan"]["value"] == 10755
        await ws.close()
        # the code is used up: nobody else can pair with it
        ws2, err = await pair(server.port, code)
        assert ws2 is None and err["error"] == "pairing_closed"
        # the token logs in, over the same (pinned) certificate
        ws3, first = await login(server.port, paired["device"], paired["token"], expect_fp=paired["fp"])
        assert ws3 is not None and first["type"] == "hello"
        await ws3.close()
        return paired
    paired = run(go())
    stats = server.connection_stats()
    assert stats["successful"] == 2       # the pairing and the later token login
    assert stats["tcp_total"] >= 3        # including the refused attempt after the one-shot code was used
    stored = json.dumps(server.cfg)
    assert paired["token"] not in stored and pairing.token_hash(paired["token"]) in stored   # only the hash is kept


def test_code_pairing_integration_uses_the_device_protocol_and_writes_safe_link_log(server):
    """Real PC server + tests/lanclient.py: the Android-style code path reaches authenticated hello."""
    server.window.open()
    code = server.window.code = "K7QM4XRT"
    server.pairing_window_event("opened")

    async def go():
        ws, paired = await pair(server.port, pairing.show_code(code), name="Android test device")
        assert ws is not None
        hello = json.loads(await ws.recv())
        scan = json.loads(await ws.recv())
        assert hello["type"] == "hello" and hello["v"] == 4
        assert hello["device"] == paired["device"] and scan["type"] == "scan"
        await ws.close()
        return paired

    paired = run(go())
    text = server.link_log.path.read_text(encoding="utf-8")
    assert "TLS established" in text
    assert "WebSocket handshake accepted" in text
    assert "challenge sent protocol=4 pairing_window=open" in text
    assert "code pairing accepted" in text
    assert "authenticated; sending hello" in text
    assert code not in text and pairing.show_code(code) not in text
    assert paired["token"] not in text and paired["proof"] not in text


def test_wrong_codes_close_the_window(server):
    code = server.window.open()
    wrong = "".join("0" if c != "0" else "1" for c in code)

    async def go():
        for i in range(pairing.MAX_ATTEMPTS):
            ws, err = await pair(server.port, wrong)
            assert ws is None and err["error"] in ("bad_code", "pairing_closed")
            server.lockout.ok("127.0.0.1")             # the address lockout is tested on its own below
        ws, err = await pair(server.port, code)        # even the right code: the window closed after 5 tries
        # it is named "out of date" (the PC window shows the next code by itself), and it pairs nothing
        assert ws is None and err["error"] == "code_expired"
    run(go())
    assert server.window.closed_reason == "too many tries"
    assert server.cfg["lan"]["devices"] == []


def test_expired_code_is_named_out_of_date_and_the_new_code_pairs(server):
    """Owner 25.11: a code that ran out says so ("the PC shows a new one"), not "wrong code"."""
    old = server.window.open()
    new = server.window.open()                       # the PC window replaced it (2 minutes are over)

    async def go():
        ws, err = await pair(server.port, old)
        assert ws is None and err == {"type": "error", "error": "code_expired"}
        assert server.window.attempts_left == pairing.MAX_ATTEMPTS     # not counted as a wrong guess
        ws, err = await pair(server.port, "".join("0" if c != "0" else "1" for c in new))
        assert ws is None and err["error"] == "bad_code"            # a code it never showed is just wrong
        ws, paired = await pair(server.port, new)
        assert ws is not None and paired["type"] == "paired"
        await ws.close()
    run(go())
    server.window.close()
    async def closed():
        ws, err = await pair(server.port, new)
        assert ws is None and err["error"] == "pairing_closed"     # window closed: nothing is remembered
    run(closed())


def test_forward_login_pins_the_device_listener_for_the_fallback(server):
    code = server.window.open()
    listener = "ab" * 32

    async def go():
        ws, paired = await pair(server.port, code)
        await ws.close()
        ws, first = await login(server.port, paired["device"], paired["token"], listener=listener)
        assert first["type"] == "hello"
        await ws.close()
        return paired
    paired = run(go())
    row = server.devices.all()[0]
    assert row["reverse_fp"] == listener
    # a listener sent with a wrong token changes nothing
    async def bad():
        ws, err = await login(server.port, paired["device"], "0" * 64, listener="cd" * 32)
        assert ws is None and err["error"] == "not_paired"
    server.lockout.ok("127.0.0.1")
    run(bad())
    assert server.devices.all()[0]["reverse_fp"] == listener


def test_machine_in_the_middle_cannot_pair(server):
    """A device that sees a different certificate computes its proof over that one: the PC refuses it."""
    code = server.window.open()

    async def go():
        ws, err = await pair(server.port, code, tamper_fp=True)
        assert ws is None and err["error"] == "bad_code"
    run(go())


def test_lockout_after_wrong_logins(server):
    async def go():
        for _ in range(3):
            await login(server.port, "ab" * 8, "cd" * 32)
        with pytest.raises(Exception) as e:
            await open_ws(server.port)
        assert "429" in str(e.value)
    run(go())


def test_forgotten_device_is_cut_off(server):
    code = server.window.open()

    async def go():
        ws, paired = await pair(server.port, code)
        await ws.recv()
        await ws.recv()
        server.devices.remove(paired["device"])
        server.drop_device(paired["device"])
        msg = json.loads(await asyncio.wait_for(ws.recv(), 3))
        assert msg == {"type": "error", "error": "revoked"}
        ws2, err = await login(server.port, paired["device"], paired["token"])
        assert ws2 is None and err["error"] == "not_paired"
    run(go())


# ------------------------------------------------------------------ after login: what a device may send

def test_only_checked_messages_do_anything(server):
    commands = []
    server.on_command = lambda action, source: (commands.append((action, source)), (True, "pressed"))[1]
    code = server.window.open()

    async def go():
        ws, paired = await pair(server.port, code, name="Max's iPad\n\x00")
        await ws.recv()
        await ws.recv()
        await ws.send(b"\x00binary")                                   # ignored
        await ws.send("{not json")                                     # ignored
        await ws.send(json.dumps({"type": "read_file", "path": "C:/Windows/win.ini"}))   # unknown: ignored
        await ws.send(json.dumps({"type": "command", "action": "v_lights; rm -rf"}))    # bad format: ignored
        await ws.send(json.dumps({"type": "gear", "gear": {"ignored": True}}))
        await ws.send(json.dumps({"type": "command", "action": "v_lights", "id": 3}))
        r = json.loads(await asyncio.wait_for(ws.recv(), 3))
        while r["type"] != "command_result":
            r = json.loads(await asyncio.wait_for(ws.recv(), 3))
        assert r == {"type": "command_result", "id": 3, "action": "v_lights", "ok": True, "reason": "pressed"}
        await ws.close()
    run(go())
    assert commands == [("v_lights", "Max's iPad")]


def test_paired_channel_setting_does_not_use_the_game_command_callback(server):
    selected, commands = [], []
    server.on_set_channel = selected.append
    server.on_command = lambda action, source: (commands.append(action), (True, "pressed"))[1]
    code = server.window.open()

    async def go():
        ws, _ = await pair(server.port, code)
        await ws.recv()                            # hello
        await ws.recv()                            # scan
        await ws.send(json.dumps({"type": "set_channel", "channel": "PTU"}))
        await asyncio.sleep(0.05)
        await ws.close()

    run(go())
    assert selected == ["PTU"] and commands == []


def test_message_flood_is_cut(server):
    calls = []
    server.on_command = lambda action, source: (calls.append(action), (True, ""))[1]
    code = server.window.open()

    async def go():
        ws, _ = await pair(server.port, code)
        for _ in range(100):
            await ws.send(json.dumps({"type": "command", "action": "v_lights"}))
        await asyncio.sleep(0.5)
        await ws.close()
    run(go())
    assert len(calls) <= 25          # burst of 20 + what refills in the time it takes


def test_parsers():
    assert parse_command({"action": "v_lights", "id": 5}) == ("v_lights", 5)
    assert parse_command({"action": "v_lights", "id": True}) == ("v_lights", None)
    assert parse_command({"action": "V_LIGHTS"}) is None and parse_command({"action": ["v_lights"]}) is None
    # This has its own narrow grammar and never reaches the game-control callback.
    assert parse_set_channel({"type": "set_channel", "channel": "auto"}) == "auto"
    assert parse_set_channel({"type": "set_channel", "channel": "PTU"}) == "PTU"
    assert parse_set_channel({"type": "set_channel", "channel": "ptu"}) is None
    assert parse_set_channel({"type": "set_channel", "channel": "../LIVE"}) is None


def test_lockout_and_rate_limit_units():
    t = [0.0]
    lock = Lockout(clock=lambda: t[0])
    lock.failed("a"), lock.failed("a")
    assert lock.wait_s("a") == 0
    lock.failed("a")
    assert lock.wait_s("a") == 30
    lock.failed("a")
    assert lock.wait_s("a") == 60
    lock.ok("a")
    assert lock.wait_s("a") == 0
    rl = RateLimit(rate=10, burst=2, clock=lambda: t[0])
    assert rl.take() and rl.take() and not rl.take()
    t[0] += 0.1
    assert rl.take()


def test_pairing_window_expires():
    t = [0.0]
    w = pairing.PairingWindow(clock=lambda: t[0])
    w.open()
    assert w.is_open and w.seconds_left() == 120
    t[0] = 121
    assert not w.is_open and w.closed_reason == "expired"


# ------------------------------------------------------------------ the hub around it

def test_hub_heartbeat_reaches_paired_device(tmp_path, monkeypatch):
    """The iPad shows 'PC stopped sending' when this heartbeat stops; it must arrive every ~2 s."""
    import time

    monkeypatch.setenv("SCSIG_DATA_DIR", str(tmp_path))
    from sc_signature.config import Config
    from sc_signature.hub import Hub

    cfg = Config(tmp_path / "config.json")
    cfg["lan"].update({"bind": "127.0.0.1", "port": 0, "bonjour": False})
    hub = Hub(cfg)
    assert hub.start_lan() is None
    registered_server = hub.server
    port = hub.server.port
    seen = []
    hub.listeners.append(seen.append)
    code = hub.open_pairing()
    assert hub.server is registered_server       # opening the code window must not re-register Bonjour

    async def go():
        ws, paired = await pair(port, code)
        t0 = time.time()
        while time.time() - t0 < 5:
            m = json.loads(await asyncio.wait_for(ws.recv(), 5))
            if m["type"] == "status":
                await ws.close()
                return paired
        return None

    try:
        paired = run(go())
        assert paired
        assert hub.server is registered_server   # pairing closes its code, not the long-lived service
        time.sleep(0.2)
        assert "paired" in seen and "clients" in seen
        assert [d["name"] for d in hub.devices.all()] == ["Test iPad"]
        assert (tmp_path / "tls" / "server.key").exists()
        hub.forget_device(paired["device"])
        assert hub.devices.all() == []
    finally:
        hub.shutdown()


def test_old_pin_is_dropped(tmp_path):
    from sc_signature.config import Config
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"config_version": 3, "lan": {"enabled": True, "pin": "1234"}}))
    c = Config(p)
    assert "pin" not in c["lan"] and c["lan"]["devices"] == [] and c["lan"]["link_enabled"] is True
    assert "1234" not in p.read_text()


# ------------------------------------------------------------------ link log and adapter changes

def test_peer_address_is_logged_at_tcp_accept_even_without_tls(server):
    """25.11 log: three TLS breaks with no address. The peer must be in link.log before TLS starts."""
    import time

    with socket.create_connection(("127.0.0.1", server.port), timeout=3) as raw:
        raw.sendall(b"not a TLS hello\r\n\r\n")
        time.sleep(0.3)
    deadline = time.time() + 5
    text = ""
    while time.time() < deadline:
        text = server.link_log.path.read_text(encoding="utf-8") if server.link_log.path.exists() else ""
        if "TLS not established" in text:
            break
        time.sleep(0.05)
    assert "TCP accepted peer=127.0.0.1; TLS pending" in text
    assert "TLS not established" in text
    assert text.index("TCP accepted peer=127.0.0.1") < text.index("TLS not established")


def test_announce_signature_ignores_virtual_adapters(monkeypatch):
    import sc_signature.lanserver as lanserver

    def adapter(address, netmask="255.255.255.0"):
        return SimpleNamespace(family=socket.AF_INET, address=address, netmask=netmask)

    adapters = {"Wi-Fi": [adapter("192.168.50.23")]}
    psutil = SimpleNamespace(net_if_addrs=lambda: dict(adapters), net_if_stats=lambda: {})
    monkeypatch.setitem(sys.modules, "psutil", psutil)
    monkeypatch.setattr(lanserver, "lan_address", lambda: "192.168.50.23")
    before = lanserver.announce_signature()
    adapters["Tailscale"] = [adapter("100.101.102.103", "255.192.0.0")]
    adapters["vEthernet (WSL)"] = [adapter("172.29.64.1", "255.255.240.0")]
    adapters["NordLynx"] = [adapter("10.44.0.2")]
    monkeypatch.setattr(lanserver, "lan_address", lambda: "10.44.0.2")   # the VPN takes the default route
    assert lanserver.announce_signature() == before == ("192.168.50.23",)
    adapters["Ethernet"] = [adapter("192.168.1.20")]
    assert lanserver.announce_signature() == ("192.168.1.20", "192.168.50.23")


def test_adapter_change_keeps_connections_and_only_reannounces(tmp_path, monkeypatch):
    """The listener is on 0.0.0.0: a new LAN address must not restart the server or drop devices."""
    monkeypatch.setenv("SCSIG_DATA_DIR", str(tmp_path))
    import sc_signature.hub as hub_module
    from sc_signature.config import Config

    cfg = Config(tmp_path / "config.json")
    cfg["lan"].update({"bind": "127.0.0.1", "port": 0, "bonjour": False})
    hub = hub_module.Hub(cfg)
    try:
        assert hub.start_lan() is None
        server = hub.server
        refreshed = []
        monkeypatch.setattr(server, "refresh_addresses", lambda: refreshed.append(True))
        monkeypatch.setattr(hub_module, "announce_signature", lambda: ("192.168.1.20", "192.168.50.23"))
        hub._last_network_check = 0.0
        import time
        deadline = time.time() + 5
        while not refreshed and time.time() < deadline:
            time.sleep(0.05)
        assert refreshed and hub.server is server     # same server object: nothing was restarted
    finally:
        hub.shutdown()


def test_reannounce_updates_bonjour_and_subnets_without_closing_clients(server, monkeypatch):
    registered = []

    async def register():
        registered.append(list(server.addresses))

    async def unregister():
        registered.append("unregistered")

    server.bonjour = True
    server._zc = ["old responder"]
    monkeypatch.setattr(server, "_register", register)
    monkeypatch.setattr(server, "_unregister", unregister)
    nets = [ipaddress.ip_network("192.168.1.0/24")]
    asyncio.run_coroutine_threadsafe(server._reannounce(["192.168.1.20"], nets), server._loop).result(5)
    assert registered == ["unregistered", ["192.168.1.20"]]
    assert server.network == nets and server.addresses == ["192.168.1.20"]
    asyncio.run_coroutine_threadsafe(server._reannounce(["192.168.1.20"], nets), server._loop).result(5)
    assert registered == ["unregistered", ["192.168.1.20"]]        # unchanged set: nothing re-announced
