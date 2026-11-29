"""The fallback transport: the PC connects to the device's temporary listener (reverse.py).

Owner 25.11: one way for the person — the phone finds the PC, the code shown on the PC is typed on the
phone, "connected". The direction of the TCP connection is chosen by the apps, never by the person: the
phone first connects to the PC; when the PC's firewall / a VPN lets nothing in, the phone opens its
listener and the PC connects to it. Pairing is the same code proof either way; without the code (or a
pairing made with one) nothing connects in either direction. A test phone below plays the Android app's
side (AppState.loginStep) over real TLS.
"""
import asyncio
import hashlib
import ipaddress
import json
import secrets
import socket
import ssl
import threading
import time

from sc_signature import pairing, tlsid
from sc_signature.reverse import (LISTENER_VERSION, ReverseConnector, _no_proxy_option, direct_discovery_targets,
                                  local_source_for_target, parse_direct_discovery_reply)

from lanclient import pair as forward_pair
import pytest


@pytest.fixture(autouse=True)
def no_lan_broadcasts(monkeypatch):
    """The tests connect by address on 127.0.0.1: no UDP discovery probes go out on the real LAN."""
    async def quiet(self):
        return None
    monkeypatch.setattr(ReverseConnector, "_start_direct_discovery", quiet)


class Cfg(dict):
    def save(self):
        pass


def wait_for(fn, seconds=8):
    end = time.time() + seconds
    while time.time() < end:
        if fn():
            return True
        time.sleep(.03)
    return False


# ------------------------------------------------------------------ discovery (as in 0.4.0)

def test_direct_discovery_reply_is_local_nonce_bound_and_tls_pinned():
    nonce = "ab" * 16
    reply = {"type": "scsig_device_v1", "v": 1, "proto": int(LISTENER_VERSION), "nonce": nonce,
             "name": "Xiaomi", "port": 49123, "id": "12" * 8}
    packet = json.dumps(reply).encode()
    networks = [ipaddress.ip_network("192.168.50.0/24")]
    target = parse_direct_discovery_reply(
        packet, ("192.168.50.23", 47654), {nonce: 1.0}, networks, source_host="192.168.50.10",
    )
    assert (target.name, target.host, target.port, target.advertised_id, target.source_host) == (
        "Xiaomi", "192.168.50.23", 49123, "12" * 8, "192.168.50.10")
    assert parse_direct_discovery_reply(packet, ("8.8.8.8", 47654), {nonce: 1.0}, networks) is None
    assert parse_direct_discovery_reply(packet, ("192.168.50.23", 47654), {"cd" * 16: 1.0}, networks) is None
    bad = json.dumps({**reply, "id": "not-a-cert-id"}).encode()
    assert parse_direct_discovery_reply(bad, ("192.168.50.23", 47654), {nonce: 1.0}, networks) is None
    old = json.dumps({k: v for k, v in reply.items() if k != "proto"}).encode()   # a 0.4.x comparison listener
    assert parse_direct_discovery_reply(old, ("192.168.50.23", 47654), {nonce: 1.0}, networks) is None


def test_direct_discovery_uses_limited_and_directed_broadcast(monkeypatch):
    from sc_signature import lanserver
    monkeypatch.setattr(lanserver, "local_network", lambda _host: ipaddress.ip_network("192.168.50.0/24"))
    assert direct_discovery_targets("192.168.50.10") == (
        ("255.255.255.255", 47654), ("192.168.50.255", 47654))


def test_local_source_for_mdns_target_uses_matching_physical_subnet(monkeypatch):
    from sc_signature import lanserver
    monkeypatch.setattr(lanserver, "local_addresses", lambda: ["10.8.0.2", "192.168.50.10"])
    monkeypatch.setattr(lanserver, "local_network", lambda host: {
        "10.8.0.2": ipaddress.ip_network("10.8.0.0/24"),
        "192.168.50.10": ipaddress.ip_network("192.168.50.0/24"),
    }.get(host))
    assert local_source_for_target("192.168.50.23") == "192.168.50.10"
    assert local_source_for_target("172.16.1.5") is None


def test_outbound_lan_websocket_disables_system_proxy_when_supported():
    def old_connect(uri, *, ssl=None):
        pass

    def new_connect(uri, *, ssl=None, proxy=True):
        pass

    assert _no_proxy_option(old_connect) == {}
    assert _no_proxy_option(new_connect) == {"proxy": None}


# ------------------------------------------------------------------ a phone with a listener

class Phone:
    """The Android app's side of a PC -> device connection (ReverseListener + AppState.loginStep).

    `code` = what the person typed; `known` = a saved pairing {"fp", "device", "token"}. The phone says
    "connected" only after the PC's `hello` arrived on an authenticated link - never on "proof sent"."""

    def __init__(self, folder, pc_cert, *, code=None, known=None):
        cert, key, self.fp = tlsid.ensure(folder)
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        self.ctx.load_cert_chain(cert, key)
        # The app accepts any self-signed client certificate and decides by its fingerprint; the stdlib
        # verifier needs that certificate named as a trust anchor to hand it over.
        self.ctx.load_verify_locations(cafile=str(pc_cert))
        if hasattr(ssl, "VERIFY_X509_PARTIAL_CHAIN"):
            self.ctx.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
        self.ctx.verify_mode = ssl.CERT_REQUIRED
        self.code = pairing.normalize_code(code) if code else None
        self.known = known
        self.port = 0
        self.sent = []            # what the phone sent (types), to prove nothing leaves without a code
        self.messages = []
        self.outcome = None       # "connected" | "refused:<error>" | "wrong_pc" | "pc_not_pairing" | "bad_proof"
        self.error = None
        self.ready = threading.Event()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._main, daemon=True)

    def start(self):
        self.thread.start()
        assert self.ready.wait(5)
        return self

    def close(self):
        self.stop.set()
        self.thread.join(5)

    def _main(self):
        asyncio.run(self._run())

    async def _send(self, ws, msg):
        self.sent.append(msg["type"])
        await ws.send(json.dumps(msg))

    async def _session(self, ws):
        ssl_obj = ws.transport.get_extra_info("ssl_object")
        pc_fp = hashlib.sha256(ssl_obj.getpeercert(binary_form=True)).hexdigest()
        if not (self.known and self.known["fp"] == pc_fp) and not self.code:
            self.outcome = "wrong_pc"             # no code typed and not the paired PC: say nothing
            return
        challenge = json.loads(await ws.recv())
        assert challenge["type"] == "challenge" and challenge["v"] == 2
        state = None
        if self.known and self.known["fp"] == pc_fp:
            await self._send(ws, {"type": "hello", "device": self.known["device"], "token": self.known["token"]})
        elif challenge["pairing"]:
            dnonce = secrets.token_hex(16)
            key = pairing.derive_key(self.code, challenge["nonce"])
            state = (key, challenge["nonce"], dnonce)
            await self._send(ws, {"type": "pair", "nonce": dnonce, "name": "Pixel 9",
                                  "proof": pairing.device_proof(key, pc_fp, challenge["nonce"], dnonce)})
        else:
            self.outcome = "pc_not_pairing"
            return
        expect_hello = state is None
        async for raw in ws:
            msg = json.loads(raw)
            if msg["type"] == "error":
                self.outcome = "refused:" + msg["error"]
                return
            if msg["type"] == "paired":
                key, nonce, dnonce = state
                if msg["proof"] != pairing.server_proof(key, pc_fp, nonce, dnonce):
                    self.outcome = "bad_proof"
                    return
                self.known = {"fp": pc_fp, "device": msg["device"], "token": msg["token"]}
                expect_hello = True
            elif msg["type"] == "hello" and expect_hello:
                self.outcome = "connected"
            elif self.outcome == "connected":
                self.messages.append(msg)
            if self.stop.is_set():
                return

    async def _run(self):
        from websockets.asyncio.server import serve

        async def handler(ws):
            try:
                await self._session(ws)
            except Exception as exc:
                if "ConnectionClosed" not in type(exc).__name__:
                    self.error = exc

        async with serve(handler, "127.0.0.1", 0, ssl=self.ctx) as server:
            self.port = server.sockets[0].getsockname()[1]
            self.ready.set()
            while not self.stop.is_set():
                await asyncio.sleep(.05)


def connector_for(tmp_path, store, window, folder="pc"):
    snap = {"scan_msg": {"scan": {"value": 10755}, "history": []}, "telemetry": None}
    c = ReverseConnector(store, tmp_path / folder, lambda: snap, window=window, bonjour=False, network=None,
                         name="GAMING-PC")
    assert c.start(), c.error
    return c


def setup(tmp_path):
    pc_cert, _, pc_fp = tlsid.ensure(tmp_path / "pc")
    cfg = Cfg(lan={"devices": []})
    return pc_cert, pc_fp, cfg, pairing.DeviceStore(cfg), pairing.PairingWindow()


# ------------------------------------------------------------------ pairing over PC -> device

def test_code_typed_on_phone_pairs_over_the_fallback_and_connected_means_data_arrived(tmp_path):
    pc_cert, pc_fp, cfg, store, window = setup(tmp_path)
    code = window.open()
    phone = Phone(tmp_path / "phone", pc_cert, code=pairing.show_code(code).lower()).start()
    connector = connector_for(tmp_path, store, window)
    connected = []
    connector.on_connected = connected.append
    try:
        assert connector.connect("127.0.0.1", phone.port, "Pixel 9")
        assert wait_for(lambda: phone.outcome == "connected" and phone.messages)
        assert phone.messages[0]["type"] == "scan"
        assert phone.known["fp"] == pc_fp                     # the phone pinned the PC's certificate
        row = cfg["lan"]["devices"][0]
        assert row["reverse_fp"] == phone.fp and row["name"] == "Pixel 9"
        assert phone.known["token"] not in json.dumps(cfg)      # only the hash is kept
        assert wait_for(lambda: connected == [row["id"]])      # the PC window may now say "Connected: Pixel 9"
        assert window.closed_reason == "paired" and not window.is_open
    finally:
        connector.stop()
        phone.close()
    assert phone.error is None


def test_without_a_code_nothing_connects_and_nothing_is_sent(tmp_path):
    pc_cert, _, cfg, store, window = setup(tmp_path)
    window.open()                                             # even with a code open on the PC
    phone = Phone(tmp_path / "phone", pc_cert).start()        # ... the phone has none typed
    connector = connector_for(tmp_path, store, window)
    try:
        assert connector.connect("127.0.0.1", phone.port, "Pixel 9")
        assert wait_for(lambda: phone.outcome is not None)
        time.sleep(.3)
        assert phone.outcome == "wrong_pc" and phone.sent == []
        assert cfg["lan"]["devices"] == [] and connector.client_count == 0 and window.is_open
    finally:
        connector.stop()
        phone.close()


def test_wrong_code_closed_window_and_old_code_are_refused_by_name_never_connected(tmp_path):
    pc_cert, _, cfg, store, window = setup(tmp_path)
    old = window.open()
    code = window.open()                                      # the PC window replaced the first code
    wrong = "".join("0" if c != "0" else "1" for c in code)
    for typed, want in ((wrong, "refused:bad_code"), (old, "refused:code_expired")):
        phone = Phone(tmp_path / f"phone-{want[8:]}", pc_cert, code=typed).start()
        connector = connector_for(tmp_path, store, window)
        try:
            assert connector.connect("127.0.0.1", phone.port, "Pixel 9")
            assert wait_for(lambda: phone.outcome is not None)
            assert phone.outcome == want and phone.known is None
        finally:
            connector.stop()
            phone.close()
    window.close()
    phone = Phone(tmp_path / "phone-closed", pc_cert, code=code).start()
    connector = connector_for(tmp_path, store, window)
    try:
        # nothing open and nothing paired: the PC does not even connect
        assert connector.connect("127.0.0.1", phone.port, "Pixel 9")
        time.sleep(.5)
        assert phone.outcome is None
        store.add("an older tablet")                          # with a paired device it connects, and refuses
        assert connector.connect("127.0.0.1", phone.port, "Pixel 9")
        assert wait_for(lambda: phone.outcome is not None)
        assert phone.outcome == "pc_not_pairing" and phone.sent == []
    finally:
        connector.stop()
        phone.close()
    assert len(cfg["lan"]["devices"]) == 1


def test_a_relay_cannot_use_the_code_shown_on_the_real_pc(tmp_path):
    """The phone's proof is computed over the certificate it sees, so only the PC that shows the code can
    answer it: another machine on the LAN with its own certificate gets nothing it can use."""
    pc_cert, _, cfg, store, window = setup(tmp_path)
    window.open()
    relay_cert, _, _ = tlsid.ensure(tmp_path / "relay")
    relay_store = pairing.DeviceStore(Cfg(lan={"devices": []}))
    relay_window = pairing.PairingWindow()
    relay_window.open()                                       # its own code, not the one the person typed
    phone = Phone(tmp_path / "phone", relay_cert, code=window.code).start()
    relay = connector_for(tmp_path, relay_store, relay_window, folder="relay")
    try:
        assert relay.connect("127.0.0.1", phone.port, "Pixel 9")
        assert wait_for(lambda: phone.outcome is not None)
        assert phone.outcome == "refused:bad_code" and phone.known is None
        assert relay_store.all() == [] and cfg["lan"]["devices"] == [] and window.is_open
    finally:
        relay.stop()
        phone.close()


# ------------------------------------------------------------------ automatic reconnect (0 actions)

def test_paired_phone_reconnects_by_itself_and_its_listener_is_pinned(tmp_path):
    pc_cert, pc_fp, cfg, store, window = setup(tmp_path)
    phone_fp = tlsid.ensure(tmp_path / "phone")[2]
    new = store.add("Pixel 9")                                # paired over device -> PC (no listener pin yet)
    known = {"fp": pc_fp, "device": new["device"], "token": new["token"]}
    phone = Phone(tmp_path / "phone", pc_cert, known=known).start()
    connector = connector_for(tmp_path, store, window)
    try:
        assert connector.connect("127.0.0.1", phone.port, "Pixel 9")
        assert wait_for(lambda: phone.outcome == "connected")
        assert phone.sent == ["hello"]                        # the token, and nothing else, no code
    finally:
        connector.stop()
        phone.close()
    assert store.all()[0]["reverse_fp"] == phone_fp          # pinned on the first token login

    # A different listener with the same (stolen) token is refused, as in 0.4.0.
    impostor = Phone(tmp_path / "impostor", pc_cert, known=known).start()
    connector = connector_for(tmp_path, store, window)
    try:
        assert connector.connect("127.0.0.1", impostor.port, "Pixel 9")
        assert wait_for(lambda: impostor.outcome is not None)
        assert impostor.outcome == "refused:not_paired" and connector.client_count == 0
    finally:
        connector.stop()
        impostor.close()


def test_phone_never_sends_its_token_to_another_pc(tmp_path):
    pc_cert, pc_fp, cfg, store, window = setup(tmp_path)
    new = store.add("Pixel 9")
    other_cert, _, _ = tlsid.ensure(tmp_path / "other")
    phone = Phone(tmp_path / "phone", other_cert,
                  known={"fp": pc_fp, "device": new["device"], "token": new["token"]}).start()
    other_store = pairing.DeviceStore(Cfg(lan={"devices": []}))
    other_store.add("something")
    other = connector_for(tmp_path, other_store, pairing.PairingWindow(), folder="other")
    try:
        assert other.connect("127.0.0.1", phone.port, "Pixel 9")
        assert wait_for(lambda: phone.outcome is not None)
        assert phone.outcome == "wrong_pc" and phone.sent == []
    finally:
        other.stop()
        phone.close()


# ------------------------------------------------------------------ the path: device -> PC, else PC -> device

def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_inbound_blocked_falls_back_to_pc_to_device_with_the_same_code(tmp_path, monkeypatch):
    """Tablet -> PC first; nothing answers (the PC's firewall drops it); then PC -> tablet carries the
    very same pairing. The person typed one code and pressed one button in both cases."""
    monkeypatch.setenv("SCSIG_DATA_DIR", str(tmp_path / "data"))
    from sc_signature.config import Config, data_dir
    from sc_signature.hub import Hub

    cfg = Config(tmp_path / "config.json")
    cfg["lan"].update({"bind": "127.0.0.1", "port": free_port(), "bonjour": False})
    hub = Hub(cfg)
    try:
        assert hub.start_lan() is None and hub.server is not None and hub.reverse is not None
        code = hub.open_pairing()
        blocked = hub.server.port
        listener, hub.server = hub.server, None
        listener.stop()                                       # the firewall: nothing gets in any more

        async def forward():
            try:
                await asyncio.wait_for(forward_pair(blocked, code), 3)
                return "connected"
            except (OSError, asyncio.TimeoutError):
                return "unreachable"
        assert asyncio.run(forward()) == "unreachable"        # step 1 failed: no false "connected"

        pc_cert = tlsid.ensure(data_dir() / "tls")[0]
        phone = Phone(tmp_path / "phone", pc_cert, code=code).start()
        try:
            hub.reverse.network = None
            assert hub.reverse.connect("127.0.0.1", phone.port, "Pixel 9")   # step 2: the PC comes to the phone
            assert wait_for(lambda: phone.outcome == "connected")
            assert wait_for(lambda: hub.last_connected == hub.devices.all()[0]["id"])
            assert hub.devices.all()[0]["reverse_fp"] == phone.fp
        finally:
            phone.close()
    finally:
        hub.stop_lan()
        hub.shutdown()


def test_listener_that_cannot_start_still_leaves_the_fallback_running(tmp_path, monkeypatch):
    monkeypatch.setenv("SCSIG_DATA_DIR", str(tmp_path / "data"))
    from sc_signature.config import Config
    from sc_signature.hub import Hub

    busy = socket.socket()
    busy.bind(("127.0.0.1", 0))
    busy.listen(1)
    cfg = Config(tmp_path / "config.json")
    cfg["lan"].update({"bind": "127.0.0.1", "port": busy.getsockname()[1], "bonjour": False})
    hub = Hub(cfg)
    try:
        error = hub.start_lan()
        assert error and hub.server is None and hub.reverse is not None
        assert hub.open_pairing()                             # pairing still works over the fallback
    finally:
        hub.stop_lan()
        hub.shutdown()
        busy.close()
