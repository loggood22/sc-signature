"""This PC's own TLS identity for the device link: a self-signed certificate made on first use.

Nobody signs it and nothing is looked up online: the devices pin its SHA-256 fingerprint when they
pair (pairing.py proves the fingerprint with the pairing code). The key never leaves this PC.
Files: <data dir>/tls/server.crt and server.key. Deleting them makes a new identity; every device
must then pair again (they say "PC identity changed").
"""
from __future__ import annotations

import datetime
import hashlib
import os
import ssl
from pathlib import Path
from typing import Tuple

CERT = "server.crt"
KEY = "server.key"


def _make(cert_path: Path, key_path: Path) -> None:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "SC Signature PC")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder()
            .subject_name(name).issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=3650 * 3))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    key_bytes = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                  serialization.NoEncryption())
    cert_path.parent.mkdir(parents=True, exist_ok=True)
    # the key is written only for this user (POSIX mode; on Windows the profile folder is already private)
    fd = os.open(str(key_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(key_bytes)
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def fingerprint_of_pem(pem: bytes) -> str:
    der = ssl.PEM_cert_to_DER_cert(pem.decode("ascii"))
    return hashlib.sha256(der).hexdigest()


def ensure(folder: Path) -> Tuple[Path, Path, str]:
    """(cert, key, fingerprint hex); makes the identity if there is none yet."""
    folder = Path(folder)
    cert_path, key_path = folder / CERT, folder / KEY
    if not (cert_path.exists() and key_path.exists()):
        _make(cert_path, key_path)
    return cert_path, key_path, fingerprint_of_pem(cert_path.read_bytes())


def server_context(cert_path: Path, key_path: Path) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(str(cert_path), str(key_path))
    return ctx


def client_context(cert_path: Path, key_path: Path) -> ssl.SSLContext:
    """TLS client side of the reverse link.

    The device uses a self-signed identity too, so the chain is deliberately not consulted here.  Its
    exact certificate is pinned by the reverse pairing transcript before any token or readings are
    accepted.  This PC's existing certificate is presented as a client certificate, which lets an
    already-paired device reject a different PC before sending its token.
    """
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    ctx.load_cert_chain(str(cert_path), str(key_path))
    return ctx


def short_id(fp: str) -> str:
    """The first 16 hex digits: what Bonjour announces and what the PC window shows to compare."""
    return fp[:16]
