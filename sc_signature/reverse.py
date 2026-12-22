"""PC-initiated device link: the fallback transport when the device cannot reach the PC.

The device first connects to the PC (lanserver.py). When that does not succeed within a few seconds -
the Windows firewall drops inbound connections on a "Public" network, the person declined the
administrator prompt, a VPN filters the LAN - the device opens a temporary TLS WebSocket listener,
announces ``_scsig-device._tcp`` (and answers a nonce-bound UDP probe for VPNs that filter mDNS), and
this connector connects to it. Only the TCP direction changes; the conversation is the same as on the
PC's own listener:

* TLS both ways: the PC presents its usual certificate as the TLS client certificate, the device its
  listener certificate. The device sends its token only to the PC certificate it pinned when it paired.
* PC -> device ``challenge`` (nonce, whether a code is open), then device -> PC ``hello`` (token) or
  ``pair`` (the PBKDF2 + HMAC proof of the code shown on the PC, bound to the PC's certificate), then
  ``paired`` with the PC's own proof. Exactly pairing.py, exactly the same checks.
* Without a pairing code (or a pairing made with one) nothing is sent and nothing is accepted. A token
  login also needs the device listener certificate pinned on the PC (pinned at pairing / first login).
* Only literal local-subnet addresses are ever connected to, from the physical adapter of that subnet.

The person never sees which direction carried the link and never confirms anything on the PC.
"""
from __future__ import annotations

import asyncio
import hashlib
import inspect
import ipaddress
import json
import re
import secrets
import socket
import ssl
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from . import pairing, tlsid
from .lanserver import (CLOSE_BAD_CODE, CLOSE_CODE_EXPIRED, CLOSE_FULL, CLOSE_HELLO, CLOSE_NOT_PAIRED,
                        CLOSE_PAIRING_CLOSED, MAX_CLIENTS, MAX_DROPS, MAX_MESSAGE, PROTOCOL_VERSION, Lockout,
                        RateLimit, local_networks, parse_command, parse_set_channel, peer_allowed, tablet_json)

SERVICE_TYPE = "_scsig-device._tcp.local."
PAIR_PATH = "/pc"
LISTENER_VERSION = "3"            # TXT v of a device listener that speaks the code protocol below
FIRST_MESSAGE_S = 10.0
DIRECT_DISCOVERY_PORT = 47654
DIRECT_DISCOVERY_MAGIC = b"SCSIG_DISCOVER_V1 "
DIRECT_DISCOVERY_INTERVAL_S = 3.0


def _peer_fp(ws) -> str:
    ssl_obj = ws.transport.get_extra_info("ssl_object")
    cert = ssl_obj.getpeercert(binary_form=True) if ssl_obj else None
    if not cert:
        raise ssl.SSLError("device did not present a certificate")
    return hashlib.sha256(cert).hexdigest()


def _host_allowed(host: str, networks=None) -> bool:
    """Resolve only a literal local address; discovery/manual UI never opens an internet destination."""
    try:
        ipaddress.ip_address(str(host).split("%")[0])
    except ValueError:
        return False
    return peer_allowed(host, local_networks() if networks is None else networks)


def _no_proxy_option(connect_fn) -> Dict[str, Any]:
    """websockets 15 follows the system proxy by default; LAN links must always stay direct.

    Versions 13 and 14 don't expose the ``proxy`` keyword, so keep the supported dependency range
    working instead of forwarding an unknown keyword to asyncio's socket constructor.
    """
    try:
        supports_proxy = "proxy" in inspect.signature(connect_fn).parameters
    except (TypeError, ValueError):
        supports_proxy = False
    return {"proxy": None} if supports_proxy else {}


@dataclass(frozen=True)
class DeviceTarget:
    name: str
    host: str
    port: int
    advertised_id: Optional[str] = None
    source_host: Optional[str] = None


def direct_discovery_targets(host: str) -> Tuple[Tuple[str, int], ...]:
    """Limited and directed IPv4 broadcasts for one physical LAN interface."""
    from .lanserver import local_network
    targets = [("255.255.255.255", DIRECT_DISCOVERY_PORT)]
    network = local_network(host)
    if network is not None and network.version == 4 and network.num_addresses > 2:
        targets.append((str(network.broadcast_address), DIRECT_DISCOVERY_PORT))
    return tuple(dict.fromkeys(targets))


def local_source_for_target(host: str) -> Optional[str]:
    """Physical local IPv4 address whose attached subnet contains ``host``.

    A VPN can own Windows' default route even for a device address learned through mDNS. Binding the
    outbound TLS socket to this source address makes Windows use the matching Wi-Fi/Ethernet route.
    """
    from .lanserver import local_addresses, local_network
    try:
        target = ipaddress.ip_address(str(host).split("%")[0])
    except ValueError:
        return None
    if target.version != 4:
        return None
    for source in local_addresses():
        network = local_network(source)
        if network is not None and target in network:
            return source
    return None


def parse_direct_discovery_reply(data: bytes, source, nonces, networks=None,
                                 source_host: Optional[str] = None) -> Optional[DeviceTarget]:
    """Accept only a small nonce-bound reply from the same local subnet as its UDP source."""
    if not isinstance(data, bytes) or len(data) > 768 or not isinstance(source, tuple) or len(source) < 2:
        return None
    host = str(source[0]).split("%")[0]
    if not _host_allowed(host, networks):
        return None
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(value, dict) or value.get("type") != "scsig_device_v1" or value.get("v") != 1:
        return None
    if str(value.get("proto")) != LISTENER_VERSION:      # 0.4.x listeners spoke the comparison protocol
        return None
    nonce = value.get("nonce")
    if not isinstance(nonce, str) or nonce not in nonces:
        return None
    port = value.get("port")
    device_id = value.get("id")
    if not isinstance(port, int) or not (0 < port < 65536):
        return None
    if not isinstance(device_id, str) or not re.fullmatch(r"[0-9a-f]{16}", device_id):
        return None
    return DeviceTarget(pairing.clean_name(str(value.get("name") or "phone")), host, port, device_id,
                        source_host)


class _DirectDiscoveryProtocol(asyncio.DatagramProtocol):
    def __init__(self, owner: "ReverseConnector", host: str) -> None:
        self.owner, self.host = owner, host
        self.transport = None
        self.task = None
        self.nonces: Dict[str, float] = {}

    def connection_made(self, transport) -> None:
        self.transport = transport
        self.task = asyncio.create_task(self._announce())

    def connection_lost(self, _exc) -> None:
        if self.task:
            self.task.cancel()

    async def _announce(self) -> None:
        while True:
            nonce = secrets.token_hex(16)
            now = time.monotonic()
            self.nonces = {key: made for key, made in self.nonces.items() if now - made < 12.0}
            self.nonces[nonce] = now
            packet = DIRECT_DISCOVERY_MAGIC + nonce.encode("ascii")
            for target in direct_discovery_targets(self.host):
                try:
                    self.transport.sendto(packet, target)
                except (OSError, RuntimeError):
                    pass
            await asyncio.sleep(DIRECT_DISCOVERY_INTERVAL_S)

    def datagram_received(self, data, source) -> None:
        target = parse_direct_discovery_reply(
            data, source, self.nonces, self.owner.network, source_host=self.host,
        )
        if target is None:
            return
        now = time.monotonic()
        if self.owner.on_event and now - self.owner._last_direct_event >= 30.0:
            self.owner._last_direct_event = now
            self.owner.on_event("direct discovery found a local device")
        self.owner._schedule(target)


class ReverseConnector:
    """Discover device listeners, race connections, and expose authenticated sockets as PC clients."""

    def __init__(self, devices: pairing.DeviceStore, tls_dir: Path, snapshot: Callable[[], Dict[str, Any]],
                 *, window: Optional[pairing.PairingWindow] = None, network="auto", bonjour: bool = True,
                 name: Optional[str] = None) -> None:
        self.devices, self.tls_dir, self.snapshot = devices, Path(tls_dir), snapshot
        self.window = window if window is not None else pairing.PairingWindow()
        self.network = local_networks() if network == "auto" else network
        self.bonjour = bonjour
        self.name = pairing.clean_name(name or socket.gethostname().split(".")[0])
        self.on_hello: Optional[Callable[[], list]] = None
        self.on_command = None
        self.on_set_channel = None
        self.on_event: Optional[Callable[[str], None]] = None
        self.on_paired: Optional[Callable[[Dict[str, Any]], None]] = None
        self.on_connected: Optional[Callable[[str], None]] = None
        self.error: Optional[str] = None
        self.lockout = Lockout()          # per device address: wrong codes / tokens pause further attempts
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._stop: Optional[asyncio.Event] = None
        self._tasks: Dict[Tuple[str, int], asyncio.Task] = {}
        self._clients: Dict[Any, str] = {}
        self._browser = None
        self._zc = None
        self._direct_transports = []
        self._ready = threading.Event()
        self._last_direct_event = 0.0
        self._ctx: Optional[ssl.SSLContext] = None
        self.pc_fp = ""

    @property
    def client_count(self) -> int:
        return len(self._clients)

    @property
    def discovery_socket_count(self) -> int:
        return len(self._direct_transports)

    @property
    def pending_connection_count(self) -> int:
        return sum(1 for task in tuple(self._tasks.values()) if not task.done())

    @property
    def connected_device_ids(self):
        try:
            return tuple(self._clients.values())
        except RuntimeError:
            return ()

    def start(self, timeout: float = 5.0) -> bool:
        try:
            cert, key, self.pc_fp = tlsid.ensure(self.tls_dir)
            self._ctx = tlsid.client_context(cert, key)
        except Exception as exc:
            self.error = f"reverse TLS unavailable: {exc}"
            return False
        self._thread = threading.Thread(target=self._thread_main, name="reverse-lan", daemon=True)
        self._thread.start()
        self._ready.wait(timeout)
        return self.error is None

    def stop(self) -> None:
        if self._loop and self._stop:
            self._loop.call_soon_threadsafe(self._stop.set)
        if self._thread:
            self._thread.join(timeout=5)

    def connect(self, host: str, port: int, name: str = "phone", advertised_id: Optional[str] = None) -> bool:
        if not _host_allowed(host, self.network) or not (0 < int(port) < 65536):
            return False
        if not self._loop or self._loop.is_closed():
            return False
        target = DeviceTarget(pairing.clean_name(name), host, int(port), advertised_id,
                              local_source_for_target(host))
        self._loop.call_soon_threadsafe(self._schedule, target)
        return True

    def refresh_addresses(self) -> None:
        """Thread-safe: the physical LAN addresses changed. Rebuild discovery on them; keep open links."""
        loop = self._loop
        if not loop or loop.is_closed():
            return
        try:
            asyncio.run_coroutine_threadsafe(self._rediscover(), loop)
        except RuntimeError:
            pass

    async def _rediscover(self) -> None:
        self.network = local_networks()
        for transport in self._direct_transports:
            transport.close()
        self._direct_transports.clear()
        if self._browser:
            self._browser.cancel()
            self._browser = None
        if self._zc:
            zc, self._zc = self._zc, None
            await asyncio.get_running_loop().run_in_executor(None, zc.close)
        await self._start_direct_discovery()
        if self.bonjour:
            try:
                self._start_browser()
            except Exception as exc:
                if self.on_event:
                    self.on_event(f"reverse discovery failed: {type(exc).__name__}")

    def publish(self, message: Dict[str, Any]) -> None:
        if not self._loop or self._loop.is_closed():
            return
        self._loop.call_soon_threadsafe(self._broadcast, message)

    def drop_device(self, dev_id: str) -> None:
        if self._loop and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._drop, dev_id)

    def _thread_main(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._run())
        except Exception as exc:
            self.error = str(exc)
            self._ready.set()
        finally:
            pending = [t for t in asyncio.all_tasks(loop) if not t.done()]
            for task in pending:
                task.cancel()
            if pending:
                loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            loop.close()

    async def _run(self) -> None:
        self._stop = asyncio.Event()
        await self._start_direct_discovery()
        if self.bonjour:
            try:
                self._start_browser()
                if self.on_event:
                    self.on_event("reverse discovery started")
            except Exception as exc:
                self.error = f"device discovery unavailable: {exc}"
                if self.on_event:
                    self.on_event(f"reverse discovery failed: {type(exc).__name__}")
                # Discovery failure must not disable the device -> PC direction.
        self._ready.set()
        await self._stop.wait()
        if self._browser:
            self._browser.cancel()
        if self._zc:
            self._zc.close()
        for transport in self._direct_transports:
            transport.close()
        self._direct_transports.clear()
        for task in list(self._tasks.values()):
            task.cancel()
        if self._tasks:
            await asyncio.gather(*list(self._tasks.values()), return_exceptions=True)

    async def _start_direct_discovery(self) -> None:
        """Firewall-free fallback: broadcast on physical LANs, receive unicast replies on the same socket."""
        from .lanserver import local_addresses
        started = 0
        for host in dict.fromkeys(a for a in local_addresses() if a != "127.0.0.1"):
            try:
                transport, _ = await self._loop.create_datagram_endpoint(
                    lambda h=host: _DirectDiscoveryProtocol(self, h),
                    local_addr=(host, 0), allow_broadcast=True,
                )
                self._direct_transports.append(transport)
                started += 1
            except (OSError, RuntimeError):
                continue
        if self.on_event:
            self.on_event(f"direct discovery started on {started} physical LAN interface(s)")

    def _start_browser(self) -> None:
        from zeroconf import ServiceBrowser, ServiceListener, Zeroconf
        owner = self

        class Listener(ServiceListener):
            def add_service(self, zc, service_type, name):
                info = zc.get_service_info(service_type, name, timeout=1500)
                if not info:
                    if owner.on_event:
                        owner.on_event("reverse discovery found unresolved service")
                    return
                props = {k.decode("ascii", "ignore"): (v or b"").decode("ascii", "ignore")
                         for k, v in info.properties.items()}
                if props.get("v") != LISTENER_VERSION:   # 0.4.x listeners spoke the comparison protocol
                    return
                # Android includes the physical Wi-Fi address explicitly.  Its NSD A record can otherwise
                # point at a private-address VPN interface when the VPN owns the default route.
                advertised = props.get("address")
                # A current Android client explicitly supplies its physical Wi-Fi IPv4 address.
                # Do not then race VPN/link-local A records from the same announcement.
                hosts = [advertised] if advertised else list(info.parsed_scoped_addresses())
                if owner.on_event:
                    owner.on_event(f"reverse discovery found device on {len(tuple(dict.fromkeys(hosts)))} address(es)")
                for host in dict.fromkeys(hosts):
                    if _host_allowed(host, owner.network):
                        owner._loop.call_soon_threadsafe(owner._schedule, DeviceTarget(
                            props.get("name") or name.removesuffix("." + SERVICE_TYPE), host, info.port,
                            props.get("id"), local_source_for_target(host)))

            def update_service(self, zc, service_type, name):
                self.add_service(zc, service_type, name)

            def remove_service(self, zc, service_type, name):
                pass

        # Browse only on this PC's LAN adapters (same list the server announces on): no mDNS on VPN/Tailscale/other links.
        from .lanserver import local_addresses
        lan = [a for a in local_addresses() if a != "127.0.0.1"]
        self._zc = Zeroconf(interfaces=lan) if lan else Zeroconf(interfaces=["127.0.0.1"])
        self._browser = ServiceBrowser(self._zc, SERVICE_TYPE, Listener())

    def _schedule(self, target: DeviceTarget) -> None:
        # Nothing to offer a device when no code is open and nothing is paired: do not even connect.
        if not self.window.is_open and not self.devices.all():
            return
        key = (target.host, target.port)
        old = self._tasks.get(key)
        if old and not old.done():
            return
        if len(self._tasks) >= 32:
            return
        task = asyncio.create_task(self._connect(target))
        self._tasks[key] = task
        task.add_done_callback(lambda _t, k=key: self._tasks.pop(k, None))

    async def _connect(self, target: DeviceTarget) -> None:
        # Discovery and the public ``connect`` method already apply this gate.  Keep it at the
        # network boundary too: even an accidentally scheduled target must never reach the internet.
        if not _host_allowed(target.host, self.network):
            return
        if len(self._clients) >= MAX_CLIENTS or self.lockout.wait_s(target.host) > 0:
            return
        from websockets.asyncio.client import connect
        authority = f"[{target.host}]" if ":" in target.host and not target.host.startswith("[") else target.host
        uri = f"wss://{authority}:{target.port}{PAIR_PATH}"
        if self.on_event:
            self.on_event(f"reverse connecting to {target.host}:{target.port}")
        try:
            route = {"local_addr": (target.source_host, 0)} if target.source_host else {}
            route.update(_no_proxy_option(connect))
            async with connect(uri, ssl=self._ctx, open_timeout=5, close_timeout=2,
                               max_size=MAX_MESSAGE, ping_interval=10, ping_timeout=20, **route) as ws:
                fp = _peer_fp(ws)
                if target.advertised_id and not fp.startswith(target.advertised_id):
                    if self.on_event:
                        self.on_event("reverse connection refused: listener certificate differs from its announcement")
                    return
                dev = await self._login(ws, target, fp)
                if dev is not None:
                    await self._serve(ws, dev)
        except (OSError, asyncio.TimeoutError, ValueError, ssl.SSLError) as exc:
            if self.on_event:
                self.on_event(f"reverse connection failed: {type(exc).__name__}")
            return
        except Exception as exc:
            if self.on_event:
                self.on_event(f"reverse link {target.host}: {type(exc).__name__}")

    async def _close(self, ws, code: int, error: str) -> None:
        if self.on_event:
            self.on_event(f"reverse closing code={code} reason={error}")
        try:
            await ws.send(json.dumps({"type": "error", "error": error}))
            await ws.close(code=code, reason=error)
        except Exception:
            pass

    async def _login(self, ws, target: DeviceTarget, device_fp: str) -> Optional[Dict[str, Any]]:
        """The PC's listener login (lanserver.LanServer._login) on a socket the PC opened.

        Returns the device row, or None after a refusal. Nothing but the challenge and a refusal is sent
        before the device proved the code or its token."""
        peer = target.host
        nonce = secrets.token_hex(16)
        window_open = self.window.is_open
        await ws.send(json.dumps({"type": "challenge", "v": PROTOCOL_VERSION, "nonce": nonce,
                                  "pairing": window_open}))
        try:
            raw = await asyncio.wait_for(ws.recv(), FIRST_MESSAGE_S)
            msg = json.loads(raw) if isinstance(raw, str) else None
        except (asyncio.TimeoutError, ValueError):
            msg = None
        if not isinstance(msg, dict):
            await self._close(ws, CLOSE_HELLO, "hello_expected")
            return None
        ws.tablet_v4 = type(msg.get("v")) is int and msg["v"] >= 4
        if msg.get("type") == "hello":
            dev = self.devices.check_reverse(msg.get("device"), msg.get("token"), device_fp)
            if dev is None:
                self.lockout.failed(peer)
                if self.on_event:
                    self.on_event("reverse token login rejected reason=not_paired")
                await self._close(ws, CLOSE_NOT_PAIRED, "not_paired")
                return None
            self.lockout.ok(peer)
            if len(self._clients) >= MAX_CLIENTS:
                await self._close(ws, CLOSE_FULL, "too_many_devices")
                return None
            if self.on_event:
                self.on_event("reverse token login accepted")
            return dev
        if msg.get("type") == "pair":
            dnonce, proof = msg.get("nonce"), msg.get("proof")
            if not (pairing.is_hex(dnonce, 32) and pairing.is_hex(proof, 64)):
                await self._close(ws, CLOSE_HELLO, "hello_expected")
                return None
            loop = asyncio.get_running_loop()
            key, why = await loop.run_in_executor(None, self.window.verify, self.pc_fp, nonce, dnonce, proof)
            if key is None:
                if why != "code_expired":
                    self.lockout.failed(peer)
                code, error = {"code_expired": (CLOSE_CODE_EXPIRED, "code_expired"),
                               "pairing_closed": (CLOSE_PAIRING_CLOSED, "pairing_closed")}.get(
                    why, (CLOSE_BAD_CODE, "bad_code"))
                await self._close(ws, code, error)
                return None
            self.lockout.ok(peer)
            new = self.devices.add(msg.get("name") or target.name, reverse_fp=device_fp)
            if self.on_event:
                self.on_event("reverse code pairing accepted; pairing window consumed")
            await ws.send(json.dumps({"type": "paired", "device": new["device"], "token": new["token"],
                                      "proof": pairing.server_proof(key, self.pc_fp, nonce, dnonce),
                                      "server": self.name}, ensure_ascii=False))
            if self.on_paired:
                try:
                    self.on_paired(new)
                except Exception:
                    pass
            return self.devices.check_reverse(new["device"], new["token"], device_fp)
        await self._close(ws, CLOSE_HELLO, "hello_expected")
        return None

    async def _serve(self, ws, dev: Optional[Dict[str, Any]]) -> None:
        if dev is None:
            return
        dev_id = str(dev["id"])
        limit, drops = RateLimit(), 0
        try:
            snap = self.snapshot()
            messages = [
                {"type": "hello", "server": self.name, "v": PROTOCOL_VERSION,
                 "time": time.time(), "device": dev_id},
                {"type": "scan", **snap.get("scan_msg", {})},
            ]
            if snap.get("telemetry") is not None:
                messages.append({"type": "telemetry", "telemetry": snap["telemetry"]})
            if self.on_hello:
                messages.extend(self.on_hello())
            for msg in messages:
                await ws.send(tablet_json(msg, ws.tablet_v4))
            self._clients[ws] = dev_id
            if self.on_connected:
                try:
                    self.on_connected(dev_id)
                except Exception:
                    pass
            async for raw in ws:
                if not limit.take():
                    drops += 1
                    if drops > MAX_DROPS:
                        await ws.close(code=1008, reason="too many messages")
                        break
                    continue
                try:
                    msg = json.loads(raw) if isinstance(raw, str) else None
                except ValueError:
                    continue
                if not isinstance(msg, dict):
                    continue
                if msg.get("type") == "command":
                    parsed = parse_command(msg)
                    if parsed is None:
                        continue
                    action, cid = parsed
                    ok, reason = (False, "control from devices is not available") if self.on_command is None else \
                        await asyncio.get_running_loop().run_in_executor(None, self.on_command, action,
                            dev.get("name", "device"), *([msg["hold_ms"]] if "hold_ms" in msg else []))
                    await ws.send(json.dumps({"type": "command_result", "id": cid, "action": action,
                                              "ok": ok, "reason": reason}, ensure_ascii=False))
                elif msg.get("type") == "set_channel":
                    channel = parse_set_channel(msg)
                    if channel is not None and self.on_set_channel is not None:
                        # The hub broadcasts ``channels`` after applying the paired device's setting.
                        await asyncio.get_running_loop().run_in_executor(None, self.on_set_channel, channel)
        finally:
            self._clients.pop(ws, None)

    def _broadcast(self, message: Dict[str, Any]) -> None:
        variants = {}
        for ws in list(self._clients):
            if ws.tablet_v4 not in variants:
                variants[ws.tablet_v4] = tablet_json(message, ws.tablet_v4)
            data = variants[ws.tablet_v4]
            asyncio.create_task(self._send(ws, data))

    async def _send(self, ws, data: str) -> None:
        try:
            await ws.send(data)
        except Exception:
            self._clients.pop(ws, None)

    def _drop(self, dev_id: str) -> None:
        for ws, current in list(self._clients.items()):
            if current == dev_id:
                self._clients.pop(ws, None)
                asyncio.create_task(ws.close(code=4004, reason="revoked"))
