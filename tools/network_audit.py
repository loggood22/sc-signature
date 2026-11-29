"""Where does the PC client open connections? Proof by Python's own audit hooks, not by reading the code.

Runs the network-facing parts of the client headless (no screen capture, no Tk): the hub with the
device link (TLS server plus outbound device discovery/client, all mDNS/LAN only) on all of this PC's LAN
adapters, demo telemetry, a gRPC telemetry
client pointed at the local game port (nothing needs to answer there) and a test device that pairs
and listens. Every socket.connect / sendto / bind / getaddrinfo and every urllib / http.client
call is recorded. Exit code 1 and a list if any destination is outside this PC and its LAN.

    python tools/network_audit.py [seconds] [--json out.json]
"""
from __future__ import annotations

import ipaddress
import json
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

EVENTS = []
SOCKETS = []
_HOOKED = ("socket.connect", "socket.sendto", "socket.sendmsg", "socket.bind", "socket.getaddrinfo",
           "socket.gethostbyname", "urllib.Request", "http.client.connect", "ftplib.connect", "smtplib.connect")


def _hook(event, args):
    if event in _HOOKED:
        try:
            EVENTS.append((event, repr(args[1] if event.startswith("socket.") and event != "socket.getaddrinfo" else args)[:200],
                           args))
        except Exception:
            EVENTS.append((event, "?", ()))


def local_ok(host) -> bool:
    """This PC, its LAN, link-local, LAN multicast (mDNS) - or the UDP 'which interface' trick (no packet)."""
    if host in ("", None, "localhost", socket.gethostname()):
        return True
    try:
        ip = ipaddress.ip_address(str(host).split("%")[0])
    except ValueError:
        return str(host).endswith(".local") or str(host).endswith(".local.")
    if str(ip) == "10.255.255.255":
        return True          # lanserver.lan_address(): connect() on UDP picks the route, sends nothing
    return ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_unspecified or (
        ip.is_multicast and (str(ip).startswith("224.0.0.") or str(ip).lower().startswith("ff02:")))


def destinations():
    out = []
    for event, text, args in EVENTS:
        host = None
        if event in ("socket.connect", "socket.sendto", "socket.sendmsg", "socket.bind"):
            addr = args[1] if len(args) > 1 else None
            if isinstance(addr, tuple) and addr:
                host = addr[0]
            elif isinstance(addr, (str, bytes)):
                host = ""             # a local (unix) socket path
        elif event == "socket.getaddrinfo":
            host = args[0] if args else None
            if isinstance(host, bytes):
                host = host.decode()
        elif event == "socket.gethostbyname":
            host = args[0]
        else:
            host = "<http/urllib call>"
        out.append((event, host, text))
    return out


def os_sockets() -> list:
    """The OS's own list of this process's sockets (sees gRPC's C core too, which bypasses Python's hooks)."""
    import os
    import subprocess
    pid = os.getpid()
    rows = []
    try:
        if sys.platform == "win32":
            out = subprocess.run(["netstat", "-ano"], capture_output=True, text=True, timeout=10).stdout
            for line in out.splitlines():
                cols = line.split()
                if cols and cols[-1] == str(pid) and len(cols) >= 4:
                    rows.append((cols[0], cols[1], cols[2] if cols[0].upper() == "TCP" else cols[2]))
        else:
            out = subprocess.run(["lsof", "-nP", "-a", "-p", str(pid), "-i"], capture_output=True, text=True,
                                 timeout=10).stdout
            for line in out.splitlines()[1:]:
                cols = line.split()
                if len(cols) >= 9:
                    name = cols[8]
                    local, _, remote = name.partition("->")
                    rows.append((cols[7], local, remote))
    except Exception as e:
        rows.append(("error", str(e), ""))
    return rows


def _host_of(endpoint: str) -> str:
    if not endpoint or endpoint in ("*:*", "*"):
        return ""
    host = endpoint.rsplit(":", 1)[0].strip("[]")
    return "" if host in ("*", "0.0.0.0", "::") else host


def run(seconds: float = 6.0) -> int:
    sys.addaudithook(_hook)
    root = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(root))
    sys.path.insert(0, str(root / "tests"))
    data = Path(tempfile.mkdtemp(prefix="scsig-audit-"))
    import os
    os.environ["SCSIG_DATA_DIR"] = str(data)
    from sc_signature.config import Config
    from sc_signature.hub import Hub
    from sc_signature.telemetry import GrpcSource, TelemetryState

    cfg = Config(data / "config.json")
    cfg["lan"].update({"bind": "auto", "port": 0, "bonjour": True})
    hub = Hub(cfg)
    err = hub.start_lan()
    if err:
        print("device link did not start:", err)
        return 2
    hub.start_telemetry(demo=True)
    grpc_src = GrpcSource("127.0.0.1:2942", TelemetryState(), retry_s=1.0)
    grpc_src.start()
    code = hub.open_pairing()
    host = hub.server.addresses[0] if hub.server.addresses else "127.0.0.1"
    port = hub.server.port

    import asyncio
    import lanclient

    async def device():
        from websockets.asyncio.client import connect
        ws = await connect(f"wss://{host}:{port}/ws", ssl=lanclient.tls_context())
        ch = json.loads(await ws.recv())
        import secrets
        from sc_signature import pairing
        dn = secrets.token_hex(16)
        key = pairing.derive_key(code, ch["nonce"])
        await ws.send(json.dumps({"type": "pair", "nonce": dn, "name": "audit device",
                                  "proof": pairing.device_proof(key, lanclient.peer_fp(ws), ch["nonce"], dn)}))
        n = 0
        t0 = time.time()
        snapshot_at = t0 + seconds / 2
        while time.time() - t0 < seconds:
            if snapshot_at and time.time() > snapshot_at:
                SOCKETS.extend(os_sockets())
                snapshot_at = 0
            try:
                await asyncio.wait_for(ws.recv(), 1.0)
                n += 1
            except asyncio.TimeoutError:
                pass
        await ws.close()
        return n

    got = asyncio.run(device())
    grpc_src.stop()
    hub.shutdown()
    time.sleep(0.5)
    dests = destinations()
    for proto, local, remote in SOCKETS:
        dests.append((f"os:{proto}", _host_of(remote), f"{local} -> {remote}"))
    bad = [(e, h, t) for e, h, t in dests if not local_ok(h)]
    hosts = sorted({str(h) for _, h, _ in dests})
    print(f"device received {got} messages; {len(dests)} network events; hosts seen: {', '.join(hosts)}")
    report = {"events": len(dests), "hosts": hosts, "outside": [list(x) for x in bad], "device_messages": got,
              "link": f"{host}:{port}", "os_sockets": [list(r) for r in SOCKETS]}
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(json.dumps(report, indent=2))
    if bad:
        print("OUTSIDE THIS PC / LAN:")
        for b in bad:
            print("  ", b)
        return 1
    print("OK: nothing outside this PC and its local network")
    return 0


if __name__ == "__main__":
    secs = float(sys.argv[1]) if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else 6.0
    sys.exit(run(secs))
