from __future__ import annotations

import hashlib
import secrets


def hash_api_key(raw: str) -> str:
    """Return a stable SHA-256 digest for an API key. The raw key is never stored."""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def generate_api_key() -> tuple[str, str, str]:
    """Return (raw_key, prefix, hash). Prefix is safe to display and log."""
    secret = secrets.token_urlsafe(32)
    prefix = f"aeth_{secrets.token_hex(4)}"
    raw = f"{prefix}_{secret}"
    return raw, prefix, hash_api_key(raw)


def key_prefix(raw: str) -> str:
    return raw[:24]
