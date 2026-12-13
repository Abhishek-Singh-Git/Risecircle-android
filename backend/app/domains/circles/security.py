"""Circle name normalization and Argon2id invitation-secret hashing."""

from __future__ import annotations

import unicodedata

from app.domains.identity.security import hash_password, verify_password


def normalize_circle_name(raw: str) -> tuple[str, str]:
    """Return (display_name, normalized_name) using trim, Unicode NFKC, and casefold."""
    display = raw.strip()
    normalized = unicodedata.normalize("NFKC", display).casefold()
    if not (3 <= len(normalized) <= 48):
        raise ValueError("circle name must normalize to 3-48 characters")
    return display, normalized


async def hash_invite_secret(secret: str) -> str:
    return await hash_password(secret)


async def verify_invite_secret(secret: str, secret_hash: str) -> bool:
    return await verify_password(secret_hash, secret)
