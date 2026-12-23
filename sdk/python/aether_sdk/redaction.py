from __future__ import annotations

from typing import Any

DEFAULT_REDACT_KEYS = {
    "api_key",
    "apikey",
    "authorization",
    "x-api-key",
    "password",
    "secret",
    "access_token",
    "refresh_token",
}


def redact(value: Any, keys: set[str] | None = None, max_chars: int = 20_000) -> Any:
    """Recursively redact sensitive keys and truncate oversized strings.

    Prompt and completion content is intentionally not redacted by default: the platform is
    designed to store it. Operators can add keys such as ``prompt`` to the redaction set.
    """
    keys = keys or DEFAULT_REDACT_KEYS
    if isinstance(value, dict):
        return {
            key: ("[REDACTED]" if str(key).lower() in keys else redact(item, keys, max_chars))
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item, keys, max_chars) for item in value]
    if isinstance(value, tuple):
        return [redact(item, keys, max_chars) for item in value]
    if isinstance(value, str) and len(value) > max_chars:
        return value[:max_chars] + f"...[truncated {len(value) - max_chars} chars]"
    return value
