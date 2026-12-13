"""Ephemeral TLS certificates for isolated loopback testing."""

from __future__ import annotations

import base64
import shutil
import ssl
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class EphemeralTls:
    cert_path: Path
    key_path: Path
    cert_der_b64: str


def _openssl_binary() -> str:
    found = shutil.which("openssl")
    if found:
        return found
    git = shutil.which("git")
    if git:
        candidate = Path(git).resolve().parent.parent / "usr/bin/openssl.exe"
        if candidate.is_file():
            return str(candidate)
    raise RuntimeError("openssl binary is required for isolated TLS testing")


def generate_loopback_tls(directory: Path) -> EphemeralTls:
    """Create a short-lived self-signed X.509 v3 certificate for localhost and 127.0.0.1."""
    cert_path = directory / "foundation-cert.pem"
    key_path = directory / "foundation-key.pem"
    openssl = _openssl_binary()
    result = subprocess.run(  # noqa: S603 - fixed arguments, no shell
        [
            openssl,
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-sha256",
            "-days",
            "1",
            "-nodes",
            "-keyout",
            str(key_path),
            "-out",
            str(cert_path),
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=DNS:localhost,IP:127.0.0.1",
            "-addext",
            "basicConstraints=critical,CA:TRUE,pathlen:0",
            "-addext",
            "keyUsage=critical,digitalSignature,keyCertSign,keyEncipherment",
            "-addext",
            "extendedKeyUsage=serverAuth",
        ],
        capture_output=True,
        check=False,
    )
    if result.returncode != 0 or not cert_path.is_file() or not key_path.is_file():
        raise RuntimeError(f"openssl certificate generation failed (exit {result.returncode})")
    der = ssl.PEM_cert_to_DER_cert(cert_path.read_text(encoding="ascii"))
    return EphemeralTls(
        cert_path=cert_path,
        key_path=key_path,
        cert_der_b64=base64.b64encode(der).decode("ascii"),
    )
