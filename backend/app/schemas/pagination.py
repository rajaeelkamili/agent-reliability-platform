from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel

ItemT = TypeVar("ItemT")


class Page(BaseModel, Generic[ItemT]):  # noqa: UP046 - classic generics are best supported by FastAPI
    """Standard envelope for every list endpoint."""

    items: list[ItemT]
    total: int
    limit: int
    offset: int
