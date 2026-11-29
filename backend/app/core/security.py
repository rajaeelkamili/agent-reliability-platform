from __future__ import annotations

from fastapi import Header, HTTPException, status

from app.config import settings


async def require_api_key(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> None:
    if not settings.require_api_key:
        return
    allowed = [k.strip() for k in settings.api_keys.split(",") if k.strip()]
    if x_api_key not in allowed:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")
