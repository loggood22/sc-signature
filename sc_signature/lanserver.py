"""The link to the devices (iPad / iPhone / Android): one TLS WebSocket for paired devices only.

What protects it (.github/SECURITY.md has the threat model):
* it listens on all of this PC's IPv4 adapters (including Windows Mobile Hotspot) and refuses peers
  outside the PC's local subnets;
* TLS with this PC's own certificate (tlsid.py); a device pins its fingerprint when it pairs;
* a device pairs once with the code shown on the PC (pairing.py: PBKDF2 + HMAC bound to the TLS
  certificate, 2 minutes, 5 tries); then it logs in with its token. Without that: nothing is sent;
* browsers are refused (any Origin header): a web page on some device cannot talk to it;
* wrong logins lock the address out with a growing pause; a limit on connections and on messages;
* after login a device can send `command` (one whitelisted key press, decided by control.py) or the narrow
  `set_channel` settings choice. The latter cannot press a key or access a file; no other command does anything.
* Bonjour (_scsig._tcp) announces the service on the LAN only (mDNS never leaves the local network).
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import re
import secrets
import socket
import threading
import time
from collections import Counter, deque
from http import HTTPStatus
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

from . import pairing

SERVICE_TYPE = "_scsig._tcp.local."
PROTOCOL_VERSION = 4

MAX_MESSAGE = 16 * 1024
FIRST_MESSAGE_S = 10.0           # hello / pair must arrive this soon after the challenge
MAX_PENDING = 16                 # connections not logged in yet
MAX_CLIENTS = 8                  # logged-in devices at the same time
RATE_PER_S = 10.0                # messages per second a device may send (burst RATE_BURST)
RATE_BURST = 20
MAX_DROPS = 200                  # dropped (too fast / malformed) messages before the PC hangs up
ACTION_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
CHANNEL_RE = re.compile(r"^[A-Z][A-Z0-9-]{0,31}$")

CLOSE_HELLO = 4000               # no or malformed first message
CLOSE_NOT_PAIRED = 4001          # unknown device or token
CLOSE_BAD_CODE = 4002            # wrong pairing code
CLOSE_PAIRING_CLOSED = 4003      # pairing is not open on the PC
CLOSE_REVOKED = 4004             # the device was removed on the PC
CLOSE_CODE_EXPIRED = 4005        # a code this PC showed before; the PC window shows a new one now
CLOSE_FULL = 4008                # too many devices
CLOSE_LOCKED = 4029              # too many wrong tries from this address


class LinkLog:
    """Opt-in rotating connection journal; callers never pass codes, proofs, tokens, or keys."""

    LIMIT = 1_000_000

    def __init__(self, path: Path, enabled=False) -> None:
        self.path = path
        self.enabled = enabled
        self._lock = threading.Lock()

    def write(self, text: str) -> None:
        on = self.enabled() if callable(self.enabled) else self.enabled
        if not on:
            return
        # Keep every event on one line even if an exception supplied control characters.
        safe = " ".join(str(text).replace("\x00", "").splitlines()).strip()
        if not safe:
            return
        try:
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                if self.path.exists() and self.path.stat().st_size > self.LIMIT:
                    old = self.path.with_suffix(".old.log")
                    if old.exists():
                        old.unlink()
                    self.path.replace(old)
                with self.path.open("a", encoding="utf-8") as f:
                    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
                    f.write(f"{stamp}.{int(time.time() * 1000) % 1000:03d} {safe}\n")
        except OSError:
            pass


def lan_address() -> str:
    """The address the OS would use to reach the LAN. A UDP connect sends no packets."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # No packet is sent, but keep even the nominal destination inside RFC1918 so the runtime audit
        # can truthfully say that the process never addresses the internet.
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def _virtual_interface(name: str) -> bool:
    """True for adapters that must not win LAN discovery merely because a VPN owns the default route."""
    normalized = str(name).lower().replace("-", " ").replace("_", " ")
    markers = (
        "vpn", "wireguard", "nordlynx", "tailscale", "zerotier", "openvpn",
        "tap windows", "wintun", "hyper v", "vethernet", "wsl", "docker",
        "vmware", "virtualbox", "loopback",
    )
    return any(marker in normalized for marker in markers)


def local_addresses() -> List[str]:
    """Physical private IPv4 addresses safe to announce, plus Windows Mobile Hotspot.

    The listener still binds every adapter and ``local_networks`` still accepts peers from every
    attached LAN. Bonjour must be narrower: a full-tunnel VPN often owns the default route, while
    the phone remains beside the PC on Wi-Fi. Announce each usable physical LAN adapter in its own
    mDNS scope and never advertise Hyper-V/WSL/VPN addresses to the phone.
    """
    physical: List[str] = []
    hotspot: List[str] = []
    try:
        import psutil  # type: ignore
        stats = getattr(psutil, "net_if_stats", dict)()
        for name, addrs in psutil.net_if_addrs().items():
            st = stats.get(name)
            if st is not None and not st.isup:
                continue  # a disconnected adapter: an iPad can never reach it
            if _virtual_interface(name):
                continue
            for addr in addrs:
                if addr.family != socket.AF_INET:
                    continue
                ip = _ip(addr.address)
                # 169.254.x is what Windows gives an adapter with no network; never offer it
                if ip is not None and not ip.is_loopback and not ip.is_unspecified and ip.is_private \
                        and not ip.is_link_local:
                    # 192.168.137.1/24 is the gateway Windows Internet Connection Sharing assigns
                    # to Mobile Hotspot. It is announced in its own mDNS scope below, never as an
                    # extra A record on the default-route interface.
                    if str(ip) == "192.168.137.1" and addr.netmask == "255.255.255.0":
                        hotspot.append(str(ip))
                    else:
                        physical.append(str(ip))
    except Exception:
        pass
    primary = lan_address()
    unique_physical = list(dict.fromkeys(physical))
    # Keep the normal no-VPN order stable, but never inject a VPN default route that wasn't found
    # on a physical adapter above.
    if primary in unique_physical:
        unique_physical.remove(primary)
        unique_physical.insert(0, primary)
    out = unique_physical + [a for a in dict.fromkeys(hotspot) if a not in unique_physical]
    return out or ["127.0.0.1"]


def announce_signature() -> Tuple[str, ...]:
    """The set of physical LAN addresses Bonjour announces on (order ignored).

    Only adapters ``local_addresses`` would announce on count, so VPN, Tailscale, WSL and Hyper-V
    adapters coming and going change nothing. The value stays in this process; it is never logged or sent.
    """
    return tuple(sorted(local_addresses()))


def _ip(host: str):
    try:
        ip = ipaddress.ip_address(str(host).split("%")[0])
    except ValueError:
        return None
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return ip


def peer_allowed(host: str, network=None) -> bool:
    """Loopback, or a private/link-local address inside one of this PC's known local subnets."""
    ip = _ip(host)
    if ip is None:
        return False
    if ip.is_loopback:
        return True
    if not (ip.is_private or ip.is_link_local) or ip.is_multicast or ip.is_unspecified:
        return False
    if network is not None and not ip.is_link_local:
        networks = network if isinstance(network, (list, tuple, set, frozenset)) else [network]
        same_version = [item for item in networks if ip.version == item.version]
        return not same_version or any(ip in item for item in same_version)
    return True


def bind_allowed(host: str) -> bool:
    """The all-IPv4-adapters listener, or a concrete loopback/private/link-local address."""
    ip = _ip(host)
    return ip is not None and (str(ip) == "0.0.0.0" or (
        not ip.is_unspecified and (ip.is_loopback or ip.is_private or ip.is_link_local)))


def local_network(host: str):
    """This PC's subnet for `host` (psutil reads the netmask); None when it cannot be told."""
    ip = _ip(host)
    if ip is None or ip.is_loopback:
        return None
    try:
        import psutil  # type: ignore
        for addrs in psutil.net_if_addrs().values():
            for a in addrs:
                if a.address == str(ip) and a.netmask:
                    return ipaddress.ip_network(f"{ip}/{a.netmask}", strict=False)
    except Exception:
        return None
    return None


def local_networks():
    """Every IPv4 subnet attached to the PC; used to accept peers from Wi-Fi, Ethernet and hotspot."""
    networks = []
    try:
        import psutil  # type: ignore
        for addrs in psutil.net_if_addrs().values():
            for addr in addrs:
                ip = _ip(addr.address)
                if addr.family == socket.AF_INET and ip is not None and not ip.is_loopback and addr.netmask:
                    try:
                        network = ipaddress.ip_network(f"{ip}/{addr.netmask}", strict=False)
                    except ValueError:
                        continue
                    if network not in networks:
                        networks.append(network)
    except Exception:
        pass
    return networks


class Lockout:
    """Wrong logins per address: from the 3rd one a pause of 30 s, doubling up to an hour."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self._fails: Dict[str, Tuple[int, float]] = {}
        self._lock = threading.Lock()

    def wait_s(self, ip: str) -> float:
        with self._lock:
            n, until = self._fails.get(ip, (0, 0.0))
            return max(0.0, until - self.clock())

    def failed(self, ip: str) -> None:
        with self._lock:
            n, _ = self._fails.get(ip, (0, 0.0))
            n += 1
            until = self.clock() + min(3600.0, 30.0 * 2 ** (n - 3)) if n >= 3 else 0.0
            self._fails[ip] = (n, until)
            if len(self._fails) > 1024:             # forget the oldest, the table must not grow forever
                for k in list(self._fails)[:256]:
                    del self._fails[k]

    def ok(self, ip: str) -> None:
        with self._lock:
            self._fails.pop(ip, None)


class RateLimit:
    """Token bucket per connection."""

    def __init__(self, rate: float = RATE_PER_S, burst: int = RATE_BURST, clock: Callable[[], float] = time.monotonic) -> None:
        self.rate, self.burst, self.clock = rate, float(burst), clock
        self.tokens = float(burst)
        self.t = clock()

    def take(self) -> bool:
        now = self.clock()
        self.tokens = min(self.burst, self.tokens + (now - self.t) * self.rate)
        self.t = now
        if self.tokens >= 1.0:
            self.tokens -= 1.0
            return True
        return False


# ------------------------------------------------------------------------- incoming messages

def _str(v: Any, n: int = 48) -> Optional[str]:
    if not isinstance(v, str):
        return None
    v = "".join(ch for ch in v if ch.isprintable()).strip()
    return v[:n] if v else None


def tablet_json(message, modern):
    """v3 iOS reverse listeners cap frames at 16 KiB. Never send them the expanded catalogue."""
    if not modern and message.get("type") == "controls":
        from .control import ADDED_NAMES
        groups = []
        for group in message.get("groups", []):
            buttons = [{k: v for k, v in b.items() if k != "holdable"} for b in group["buttons"]
                       if b["action"] not in ADDED_NAMES]
            if buttons:
                groups.append({**group, "buttons": buttons})
        message = {**message, "groups": groups}
    if not modern and message.get("type") == "telemetry":
        tel = message["telemetry"]
        frames = dict(tel.get("frames", {}))
        for key in ("activity", "log_quantum", "transform_known"):
            frames.pop(key, None)
        if "missions" in frames.get("actor", {}).get("state", {}):
            actor = frames["actor"]
            frames["actor"] = {**actor, "state": {k: v for k, v in actor["state"].items() if k != "missions"}}
        message = {**message, "telemetry": {**tel, "frames": frames}}
    return json.dumps(message, separators=(",", ":"), ensure_ascii=False)


def parse_command(msg: Dict[str, Any]) -> Optional[Tuple[str, Optional[int]]]:
    """(action, id) of a well-formed command; the action list itself is checked by control.py."""
    action = msg.get("action")
    if not isinstance(action, str) or not (ACTION_RE.fullmatch(action) or action == "toggleEquipHelmet"):
        return None
    if type(msg.get("hold_ms", 0)) is not int or not 0 <= msg.get("hold_ms", 0) <= 0xffffffff:
        return None
    cid = msg.get("id")
    if not (isinstance(cid, int) and not isinstance(cid, bool) and 0 <= cid < 2 ** 31):
        cid = None
    return action, cid


def parse_set_channel(msg: Dict[str, Any]) -> Optional[str]:
    """A paired device's settings choice: ``auto`` or one discovered uppercase channel name."""
    channel = msg.get("channel")
    if channel == "auto":
        return channel
    return channel if isinstance(channel, str) and CHANNEL_RE.fullmatch(channel) else None


class LanServer:
    def __init__(self, host: str, port: int, devices: pairing.DeviceStore, pairing_window: pairing.PairingWindow,
                 snapshot, tls_dir, bonjour: bool = True, name: Optional[str] = None,
                 network="auto", logging_enabled=False) -> None:
        self.host = host
        self.port = port
        self.devices = devices
        self.window = pairing_window
        self.snapshot = snapshot  # () -> {"scan_msg": {...}, "telemetry": {...} | None}
        self.tls_dir = tls_dir
        self.bonjour = bonjour
        self.name = pairing.clean_name(name or socket.gethostname().split(".")[0])
        self.addresses = local_addresses() if host == "0.0.0.0" else [host]
        if network == "auto":
            self.network = local_networks() if host == "0.0.0.0" else local_network(host)
        else:
            self.network = network
        self.fingerprint = ""
        self.lockout = Lockout()
        self._ssl = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._clients: Dict[Any, str] = {}        # websocket -> device id
        self._pending = 0
        self._ready = threading.Event()
        self._stopped: Optional[asyncio.Event] = None
        self._zc = []
        self._info = []
        self._stats_lock = threading.Lock()
        self._started_at: Optional[float] = None
        self._tcp_total = 0
        self._tcp_recent: Deque[float] = deque()
        self._refusals: Counter = Counter()
        self._successful = 0
        self.error: Optional[str] = None
        self.bonjour_error: Optional[str] = None
        self.on_command = None     # (action, device name) -> (ok, reason); None = commands refused
        self.on_set_channel = None # (channel) -> bool; paired settings only, never a game-input command
        self.on_hello = None       # () -> list of extra messages for a newly logged-in device
        self.on_paired: Optional[Callable[[Dict[str, Any]], None]] = None
        # (device id) after hello and the first data reached the socket: the device is really connected
        self.on_connected: Optional[Callable[[str], None]] = None
        self.events: List[Tuple[float, str]] = []   # last security events for the PC window (no data)
        self.link_log = LinkLog(Path(tls_dir).parent / "logs" / "link.log", logging_enabled)
        self._connection_seq = 0

    # ---------------------------------------------------------------- public
    def start(self, timeout: float = 5.0) -> bool:
        if not bind_allowed(self.host):
            self.error = f"refusing to listen on {self.host}: only this PC's LAN address"
            return False
        try:
            from . import tlsid
            cert, key, self.fingerprint = tlsid.ensure(self.tls_dir)
            self._ssl = tlsid.server_context(cert, key)
        except Exception as e:     # no TLS = no link (never a plain-text fallback)
            self.error = f"TLS unavailable: {e}"
            self.link_log.write(f"server TLS setup failed: {type(e).__name__}")
            return False
        self._thread = threading.Thread(target=self._thread_main, name="lan", daemon=True)
        self._thread.start()
        self._ready.wait(timeout)
        return self.error is None

    def stop(self) -> None:
        if self._loop and self._stopped:
            self._loop.call_soon_threadsafe(self._stopped.set)
        if self._thread:
            self._thread.join(timeout=5)

    def publish(self, message: Dict[str, Any]) -> None:
        """Thread-safe: send one JSON message to every logged-in device."""
        loop = self._loop
        if not loop or loop.is_closed():
            return
        try:
            loop.call_soon_threadsafe(self._broadcast, message)
        except RuntimeError:  # loop closed between the check and the call (shutdown)
            pass

    def refresh_addresses(self) -> None:
        """Thread-safe: re-announce on the current physical LAN addresses. Connections are not touched.

        The listener is on 0.0.0.0, so a new adapter is reachable at once; only Bonjour and the list of
        local subnets (``peer_allowed``) must follow it."""
        if self.host != "0.0.0.0":
            return
        loop = self._loop
        if not loop or loop.is_closed():
            return
        addresses, networks = local_addresses(), local_networks()
        try:
            asyncio.run_coroutine_threadsafe(self._reannounce(addresses, networks), loop)
        except RuntimeError:
            pass

    def drop_device(self, dev_id: str) -> None:
        """A device removed on the PC is disconnected at once."""
        loop = self._loop
        if loop and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(self._drop, dev_id)
            except RuntimeError:
                pass

    @property
    def client_count(self) -> int:
        return len(self._clients)

    @property
    def connected_device_ids(self):
        try:
            return tuple(self._clients.values())
        except RuntimeError:
            return ()

    @property
    def short_id(self) -> str:
        return self.fingerprint[:16]

    @property
    def address_text(self) -> str:
        return ", ".join(f"{host}:{self.port}" for host in self.addresses)

    @property
    def bonjour_status(self) -> str:
        if not self.bonjour:
            return "disabled"
        if self.bonjour_error:
            return f"failed: {type(self.bonjour_error).__name__ if not isinstance(self.bonjour_error, str) else self.bonjour_error}"
        if self._zc and self._info:
            return "registered"
        return "starting"

    def connection_stats(self) -> Dict[str, Any]:
        """Thread-safe counters used by diagnostics; recent means raw TCP arrivals in the last 60 seconds."""
        now = time.monotonic()
        with self._stats_lock:
            self._trim_recent(now)
            started = self._started_at
            return {
                "tcp_total": self._tcp_total,
                "tcp_last_60s": len(self._tcp_recent),
                "refused": dict(sorted(self._refusals.items())),
                "successful": self._successful,
                "running_s": max(0.0, now - started) if started is not None else 0.0,
            }

    # --------------------------------------------------------------- internals
    def _event(self, text: str) -> None:
        self.events.append((time.time(), text))
        del self.events[:-50]

    @staticmethod
    def _connection_id(connection) -> str:
        return str(getattr(connection, "link_id", "?"))

    def _link(self, connection, text: str) -> None:
        self.link_log.write(f"connection={self._connection_id(connection)} {text}")

    def pairing_window_event(self, event: str) -> None:
        """Record window state without recording the code itself."""
        self.link_log.write(f"pairing window {event}")

    def _trim_recent(self, now: float) -> None:
        while self._tcp_recent and now - self._tcp_recent[0] > 60.0:
            self._tcp_recent.popleft()

    def _tcp_connected(self) -> None:
        now = time.monotonic()
        with self._stats_lock:
            self._tcp_total += 1
            self._tcp_recent.append(now)
            self._trim_recent(now)

    def _refused(self, code: str) -> None:
        with self._stats_lock:
            self._refusals[str(code)] += 1

    def _accepted(self) -> None:
        with self._stats_lock:
            self._successful += 1

    def _thread_main(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._serve())
        except Exception as e:
            self.error = str(e)
            self._ready.set()
        finally:
            pending = [t for t in asyncio.all_tasks(loop) if not t.done()]
            for t in pending:
                t.cancel()
            if pending:
                loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            loop.close()

    async def _serve(self) -> None:
        from websockets.asyncio.server import ServerConnection, serve
        owner = self

        class CountedConnection(ServerConnection):
            """TLS is started here, after the TCP accept, so the peer's address is in link.log even when
            the handshake never completes (a wrong port, a stale app, a captive network)."""

            def __init__(self, *args, **kwargs) -> None:
                super().__init__(*args, **kwargs)
                owner._connection_seq += 1
                self.link_id = owner._connection_seq
                self._tls_task = None
                self._wired = False
                owner._tcp_connected()

            def connection_made(self, transport) -> None:
                if self._tls_task is None and owner._ssl is not None:
                    peer = transport.get_extra_info("peername")
                    host = peer[0] if isinstance(peer, tuple) and peer else "unknown"
                    owner._link(self, f"TCP accepted peer={host}; TLS pending")
                    transport.pause_reading()       # nothing may reach the WebSocket before TLS
                    self._tls_task = asyncio.ensure_future(self._start_tls(transport))
                    return
                self._wired = True
                super().connection_made(transport)

            async def _start_tls(self, raw) -> None:
                loop = asyncio.get_running_loop()
                try:
                    secure = await loop.start_tls(raw, self, owner._ssl, server_side=True,
                                                  ssl_handshake_timeout=8)
                except Exception as e:
                    owner._link(self, f"TLS not established reason={type(e).__name__}")
                    raw.close()
                    return
                if secure is None:
                    owner._link(self, "TLS not established reason=closed_during_handshake")
                    raw.close()
                    return
                owner._link(self, "TLS established")
                self._wired = True
                super().connection_made(secure)

            def connection_lost(self, exc) -> None:
                reason = "clean" if exc is None else type(exc).__name__
                owner._link(self, f"transport closed reason={reason}")
                if self._wired:             # closed before TLS: the WebSocket side never started
                    super().connection_lost(exc)

        self._stopped = asyncio.Event()
        self._started_at = time.monotonic()
        # TLS is mandatory and started per connection by CountedConnection (never a plain-text fallback).
        async with serve(self._handler, self.host, self.port, process_request=self._http,
                         max_size=MAX_MESSAGE, max_queue=16, ping_interval=10, ping_timeout=20,
                         open_timeout=8, close_timeout=2, server_header=None,
                         create_connection=CountedConnection) as server:
            if self.port == 0:
                self.port = list(server.sockets)[0].getsockname()[1]
            self.link_log.write(f"server listening on {self.host}:{self.port}; TLS ready; protocol={PROTOCOL_VERSION}")
            self._ready.set()
            if self.bonjour:
                try:
                    await self._register()
                except Exception as e:  # Bonjour is a convenience; the address can still be typed on the device
                    self.bonjour_error = str(e)
            await self._stopped.wait()
            await self._unregister()

    async def _register(self) -> None:
        # Must be the asyncio API: the sync Zeroconf calls block forever inside a running loop.
        from zeroconf import IPVersion, ServiceInfo
        from zeroconf.asyncio import AsyncZeroconf
        props = {"v": str(PROTOCOL_VERSION), "path": "/ws", "auth": "pair", "tls": "1", "id": self.short_id}
        addresses = self.addresses or ["127.0.0.1"]
        # One responder and one A record per interface. If Mobile Hotspot is active, a phone on
        # Wi-Fi sees only the Wi-Fi address and a tablet on the hotspot sees only 192.168.137.1.
        # Putting both addresses in one ServiceInfo lets Android choose the unreachable one.
        for address in addresses:
            info = ServiceInfo(
                SERVICE_TYPE, f"{self.name}.{SERVICE_TYPE}",
                addresses=[socket.inet_aton(address)], port=self.port, properties=props,
                server=f"scsig-{self.short_id[:8]}.local.",
            )
            # Even the loopback fallback must be explicitly scoped.  Leaving ``interfaces`` unset
            # lets zeroconf select every adapter, including a VPN, while the TCP server itself is
            # intentionally bound to 127.0.0.1.
            zc = AsyncZeroconf(interfaces=[address], ip_version=IPVersion.V4Only)
            try:
                await zc.async_register_service(info, allow_name_change=True)
            except Exception:
                await zc.async_close()
                raise
            self._info.append(info)
            self._zc.append(zc)

    async def _reannounce(self, addresses: List[str], networks) -> None:
        self.network = networks
        if addresses == self.addresses and (self._zc or not self.bonjour):
            return
        self.addresses = addresses
        self.link_log.write(f"LAN addresses changed; announcing on {len(addresses)} address(es); "
                            f"{len(self._clients)} connection(s) kept")
        if not self.bonjour:
            return
        await self._unregister()
        try:
            await self._register()
            self.bonjour_error = None
        except Exception as e:
            self.bonjour_error = str(e)

    async def _unregister(self) -> None:
        pairs = list(zip(self._zc, self._info))
        self._zc, self._info = [], []
        for zc, info in pairs:
            try:
                await zc.async_unregister_service(info)
            except Exception:
                pass
            try:
                await zc.async_close()
            except Exception:
                pass

    def _http(self, connection, request):
        """Before the WebSocket handshake: who may even start one. Plain HTTP gets nothing (no web page, no files)."""
        peer = connection.remote_address[0] if connection.remote_address else ""
        if not peer_allowed(peer, self.network):
            self._event(f"refused {peer}: not in this network")
            self._refused("http_403_lan")
            self._link(connection, "WebSocket handshake rejected reason=peer_not_allowed")
            return connection.respond(HTTPStatus.FORBIDDEN, "LAN only\n")
        if request.headers.get("Origin") is not None:
            # a browser: a web page somewhere must not reach the PC, whatever it is
            self._event(f"refused a browser page from {peer}")
            self._refused("http_403_origin")
            self._link(connection, "WebSocket handshake rejected reason=browser_origin")
            return connection.respond(HTTPStatus.FORBIDDEN, "not for browsers\n")
        if urlsplit(request.path).path not in ("/ws", "/"):
            self._refused("http_404")
            self._link(connection, "WebSocket handshake rejected reason=wrong_path")
            return connection.respond(HTTPStatus.NOT_FOUND, "not found\n")
        if request.headers.get("Upgrade", "").lower() != "websocket":
            self._refused("http_426")
            self._link(connection, "WebSocket handshake rejected reason=upgrade_required")
            return connection.respond(HTTPStatus.UPGRADE_REQUIRED, "SC Signature app only\n")
        if self.lockout.wait_s(peer) > 0:
            self._refused("http_429")
            self._link(connection, "WebSocket handshake rejected reason=address_locked")
            return connection.respond(HTTPStatus.TOO_MANY_REQUESTS, "too many wrong tries, wait\n")
        if self._pending >= MAX_PENDING:
            self._refused("http_503")
            self._link(connection, "WebSocket handshake rejected reason=busy")
            return connection.respond(HTTPStatus.SERVICE_UNAVAILABLE, "busy\n")
        self._link(connection, f"WebSocket handshake accepted path={urlsplit(request.path).path}")
        return None

    async def _close(self, ws, code: int, error: str) -> None:
        self._refused(error)
        self._link(ws, f"closing code={code} reason={error}")
        try:
            await ws.send(json.dumps({"type": "error", "error": error}))
            await ws.close(code=code, reason=error)
        except Exception:
            pass

    async def _login(self, ws, peer: str) -> Optional[str]:
        """Challenge, then a hello (token) or a pair (code proof). Returns the device id, or None (closed)."""
        nonce = secrets.token_hex(16)
        window_open = self.window.is_open
        await ws.send(json.dumps({"type": "challenge", "v": PROTOCOL_VERSION, "nonce": nonce,
                                  "pairing": window_open}))
        self._link(ws, f"challenge sent protocol={PROTOCOL_VERSION} pairing_window={'open' if window_open else 'closed'}")
        try:
            raw = await asyncio.wait_for(ws.recv(), timeout=FIRST_MESSAGE_S)
            msg = json.loads(raw) if isinstance(raw, str) else None
        except asyncio.TimeoutError:
            self._link(ws, "handshake failed reason=first_message_timeout")
            msg = None
        except ValueError:
            self._link(ws, "handshake failed reason=invalid_json")
            msg = None
        except Exception as e:
            self._link(ws, f"handshake stopped before first message reason={type(e).__name__}")
            msg = None
        if not isinstance(msg, dict):
            await self._close(ws, CLOSE_HELLO, "hello_expected")
            return None
        ws.tablet_v4 = type(msg.get("v")) is int and msg["v"] >= 4
        if msg.get("type") == "hello":
            self._link(ws, "handshake received type=hello")
            dev = self.devices.check(msg.get("device"), msg.get("token"))
            if dev is None:
                self.lockout.failed(peer)
                self._event(f"refused {peer}: not a paired device")
                self._link(ws, "token login rejected reason=not_paired")
                await self._close(ws, CLOSE_NOT_PAIRED, "not_paired")
                return None
            self.lockout.ok(peer)
            if len(self._clients) >= MAX_CLIENTS:
                self._link(ws, "token login rejected reason=too_many_devices")
                await self._close(ws, CLOSE_FULL, "too_many_devices")
                return None
            # The device's own listener certificate (for the PC -> device fallback), sent only after the
            # device checked this PC's certificate against its pin; the token above proves the device.
            if pairing.is_hex(msg.get("listener"), 64):
                self.devices.pin_listener(dev["id"], msg["listener"])
            self._link(ws, "token login accepted")
            return dev["id"]
        if msg.get("type") == "pair":
            self._link(ws, "handshake received type=pair")
            dnonce, proof = msg.get("nonce"), msg.get("proof")
            if not (pairing.is_hex(dnonce, 32) and pairing.is_hex(proof, 64)):
                self._link(ws, "code pairing rejected reason=malformed_proof")
                await self._close(ws, CLOSE_HELLO, "hello_expected")
                return None
            loop = asyncio.get_running_loop()
            key, why = await loop.run_in_executor(None, self.window.verify, self.fingerprint, nonce, dnonce, proof)
            if key is None:
                if why == "code_expired":
                    self._link(ws, "code pairing rejected reason=code_expired")
                    await self._close(ws, CLOSE_CODE_EXPIRED, "code_expired")
                    return None
                self.lockout.failed(peer)
                if why == "pairing_closed":
                    self._link(ws, "code pairing rejected reason=pairing_window_closed")
                    await self._close(ws, CLOSE_PAIRING_CLOSED, "pairing_closed")
                    return None
                self._event(f"wrong pairing code from {peer}")
                self._link(ws, "code pairing rejected reason=bad_code_or_proof")
                await self._close(ws, CLOSE_BAD_CODE, "bad_code")
                return None
            self.lockout.ok(peer)
            listener = msg.get("listener")
            new = self.devices.add(msg.get("name"), reverse_fp=listener if pairing.is_hex(listener, 64) else None)
            self._event(f"paired {pairing.clean_name(msg.get('name'))} ({peer})")
            self._link(ws, "code pairing accepted; pairing window consumed")
            await ws.send(json.dumps({"type": "paired", "device": new["device"], "token": new["token"],
                                      "proof": pairing.server_proof(key, self.fingerprint, nonce, dnonce),
                                      "server": self.name}, ensure_ascii=False))
            if self.on_paired:
                try:
                    self.on_paired(new)
                except Exception:
                    pass
            return new["device"]
        self._link(ws, "handshake rejected reason=unexpected_first_message")
        await self._close(ws, CLOSE_HELLO, "hello_expected")
        return None

    async def _handler(self, ws) -> None:
        peer = ws.remote_address[0] if ws.remote_address else ""
        self._pending += 1
        try:
            dev_id = await self._login(ws, peer)
        except Exception as e:
            self._link(ws, f"handshake failed reason={type(e).__name__}")
            dev_id = None
        finally:
            self._pending -= 1
        if dev_id is None:
            return
        self._accepted()
        self._link(ws, "authenticated; sending hello")
        dev_name = next((d.get("name", "device") for d in self.devices.all() if d.get("id") == dev_id), "device")
        try:
            snap = self.snapshot()
            await ws.send(json.dumps({"type": "hello", "server": self.name, "v": PROTOCOL_VERSION,
                                      "time": time.time(), "device": dev_id}, ensure_ascii=False))
            await ws.send(json.dumps({"type": "scan", **snap.get("scan_msg", {})}, ensure_ascii=False))
            if snap.get("telemetry") is not None:
                await ws.send(tablet_json({"type": "telemetry", "telemetry": snap["telemetry"]}, ws.tablet_v4))
            if self.on_hello:
                for extra in self.on_hello():
                    await ws.send(tablet_json(extra, ws.tablet_v4))
        except Exception as e:
            self._link(ws, f"initial messages failed reason={type(e).__name__}")
            return
        self._clients[ws] = dev_id
        if self.on_connected:
            try:
                self.on_connected(dev_id)
            except Exception:
                pass
        limit = RateLimit()
        drops = 0
        loop = asyncio.get_running_loop()
        try:
            async for raw in ws:  # one "command" = one key press (or a refusal); nothing else is accepted
                msg = None
                if isinstance(raw, str) and limit.take():
                    try:
                        msg = json.loads(raw)
                    except ValueError:
                        msg = None
                if not isinstance(msg, dict) or not isinstance(msg.get("type"), str):
                    drops += 1
                    if drops > MAX_DROPS:
                        await ws.close(code=1008, reason="too many bad messages")
                        break
                    continue
                kind = msg["type"]
                if kind == "command":
                    parsed = parse_command(msg)
                    if parsed is None:
                        drops += 1
                        continue
                    action, cid = parsed
                    if self.on_command is None:
                        ok, reason = False, "control from devices is not available"
                    else:
                        ok, reason = await loop.run_in_executor(None, self.on_command, action, dev_name,
                                                               *([msg["hold_ms"]] if "hold_ms" in msg else []))
                    await ws.send(json.dumps({"type": "command_result", "id": cid, "action": action,
                                              "ok": ok, "reason": reason}, ensure_ascii=False))
                elif kind == "set_channel":
                    channel = parse_set_channel(msg)
                    if channel is None or self.on_set_channel is None:
                        drops += 1
                        continue
                    # The callback publishes a fresh ``channels`` message with the applied active build.
                    await loop.run_in_executor(None, self.on_set_channel, channel)
                # any other type: ignored (newer clients may know more messages)
        except Exception as e:
            self._link(ws, f"message loop stopped reason={type(e).__name__}")
        finally:
            self._clients.pop(ws, None)
            code = getattr(ws, "close_code", None)
            raw_reason = getattr(ws, "close_reason", None)
            safe_reasons = {"hello_expected", "not_paired", "bad_code", "pairing_closed", "code_expired", "revoked",
                            "too_many_devices", "too many bad messages"}
            reason = raw_reason if raw_reason in safe_reasons else ("none" if not raw_reason else "peer_supplied")
            self._link(ws, f"WebSocket closed code={code} reason={reason}")

    def _drop(self, dev_id: str) -> None:
        for ws, d in list(self._clients.items()):
            if d == dev_id:
                self._clients.pop(ws, None)
                asyncio.ensure_future(self._close(ws, CLOSE_REVOKED, "revoked"))

    def _broadcast(self, message: Dict[str, Any]) -> None:
        variants = {}
        for ws in list(self._clients):
            if ws.tablet_v4 not in variants:
                variants[ws.tablet_v4] = tablet_json(message, ws.tablet_v4)
            data = variants[ws.tablet_v4]
            asyncio.ensure_future(self._send(ws, data))

    async def _send(self, ws, data: str) -> None:
        try:
            await ws.send(data)
        except Exception:
            self._clients.pop(ws, None)
