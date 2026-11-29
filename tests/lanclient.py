"""A device for the tests: TLS WebSocket, pairing with the code, login with the token (as the apps do)."""
from __future__ import annotations

import hashlib
import json
import secrets
import ssl
from typing import Optional

from sc_signature import pairing


def tls_context() -> ssl.SSLContext:
    """Like the apps before pinning: accept the certificate, then compare its fingerprint ourselves."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def peer_fp(ws) -> str:
    der = ws.transport.get_extra_info("ssl_object").getpeercert(binary_form=True)
    return hashlib.sha256(der).hexdigest()


async def open_ws(port: int, path: str = "/ws", **kw):
    from websockets.asyncio.client import connect
    return await connect(f"wss://127.0.0.1:{port}{path}", ssl=tls_context(), **kw)


async def pair(port: int, code: str, name: str = "Test iPad", tamper_fp: bool = False):
    """Pair with `code`. Returns (ws logged in, paired message) or (None, error message)."""
    ws = await open_ws(port)
    ch = json.loads(await ws.recv())
    assert ch["type"] == "challenge"
    assert ch["v"] == 2 and isinstance(ch["pairing"], bool)
    fp = peer_fp(ws)
    if tamper_fp:                         # a device that sees another certificate (a machine in the middle)
        fp = "0" * 64
    dnonce = secrets.token_hex(16)
    key = pairing.derive_key(pairing.normalize_code(code) or "00000000", ch["nonce"])
    await ws.send(json.dumps({"type": "pair", "nonce": dnonce, "name": name,
                              "proof": pairing.device_proof(key, fp, ch["nonce"], dnonce)}))
    reply = json.loads(await ws.recv())
    if reply["type"] != "paired":
        await ws.close()
        return None, reply
    assert reply["proof"] == pairing.server_proof(key, fp, ch["nonce"], dnonce), "the PC proves the code too"
    reply["fp"] = fp
    return ws, reply


async def login(port: int, device: str, token: str, expect_fp: Optional[str] = None,
                listener: Optional[str] = None):
    ws = await open_ws(port)
    ch = json.loads(await ws.recv())
    assert ch["type"] == "challenge"
    if expect_fp is not None:
        assert peer_fp(ws) == expect_fp, "pinned certificate"
    hello = {"type": "hello", "device": device, "token": token}
    if listener is not None:
        hello["listener"] = listener
    await ws.send(json.dumps(hello))
    first = json.loads(await ws.recv())
    if first["type"] != "hello":
        await ws.close()
        return None, first
    return ws, first
