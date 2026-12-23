from __future__ import annotations

import uuid
from urllib.parse import urlsplit

from sqlalchemy import select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.pagination import PageParams, fetch_page
from app.models.entities import LLMModel
from app.schemas.models import LLMModelCreate

DEFAULT_MODELS = [
    {
        "name": "GPT-4o",
        "provider": "openai",
        "model_id": "gpt-4o",
        "context_window": 128000,
        "cost_input_per_1k": 0.0025,
        "cost_output_per_1k": 0.01,
        "supports_vision": True,
        "tags": ["flagship", "vision"],
    },
    {
        "name": "GPT-4o mini",
        "provider": "openai",
        "model_id": "gpt-4o-mini",
        "context_window": 128000,
        "cost_input_per_1k": 0.00015,
        "cost_output_per_1k": 0.0006,
        "tags": ["cheap", "fast"],
    },
    {
        "name": "GPT-4.1",
        "provider": "openai",
        "model_id": "gpt-4.1",
        "context_window": 1000000,
        "cost_input_per_1k": 0.002,
        "cost_output_per_1k": 0.008,
        "supports_vision": True,
        "tags": ["flagship"],
    },
    {
        "name": "Claude 3.5 Sonnet",
        "provider": "anthropic",
        "model_id": "claude-3-5-sonnet-20241022",
        "context_window": 200000,
        "cost_input_per_1k": 0.003,
        "cost_output_per_1k": 0.015,
        "supports_vision": True,
        "tags": ["flagship"],
    },
    {
        "name": "Claude 3.5 Haiku",
        "provider": "anthropic",
        "model_id": "claude-3-5-haiku-20241022",
        "context_window": 200000,
        "cost_input_per_1k": 0.0008,
        "cost_output_per_1k": 0.004,
        "tags": ["cheap", "fast"],
    },
    {
        "name": "Gemini 2.0 Flash",
        "provider": "google",
        "model_id": "gemini-2.0-flash",
        "context_window": 1000000,
        "cost_input_per_1k": 0.0001,
        "cost_output_per_1k": 0.0004,
        "supports_vision": True,
        "tags": ["cheap", "fast", "vision"],
    },
    {
        "name": "Llama 3.3 70B",
        "provider": "meta",
        "model_id": "llama-3.3-70b",
        "context_window": 128000,
        "cost_input_per_1k": 0.0006,
        "cost_output_per_1k": 0.0006,
        "tags": ["open", "cheap"],
    },
]

# Usable on Groq's free plan within its rate limits. Prices are Groq's paid list
# prices (checked 2026-12-23), so cost comparisons stay meaningful.
GROQ_MODELS = [
    {
        "name": "GPT-OSS 120B",
        "provider": "groq",
        "model_id": "openai/gpt-oss-120b",
        "context_window": 131072,
        "cost_input_per_1k": 0.00033,
        "cost_output_per_1k": 0.00071,
        "tags": ["open", "flagship"],
    },
    {
        "name": "GPT-OSS 20B",
        "provider": "groq",
        "model_id": "openai/gpt-oss-20b",
        "context_window": 131072,
        "cost_input_per_1k": 0.00017,
        "cost_output_per_1k": 0.00036,
        "tags": ["open", "cheap", "fast"],
    },
]


def uses_groq() -> bool:
    host = urlsplit(settings.openai_base_url or "").hostname or ""
    return host == "groq.com" or host.endswith(".groq.com")


async def _set_active(
    db: AsyncSession, tenant_id: uuid.UUID, presets: list[dict], active: bool
) -> None:
    keys = [(preset["provider"], preset["model_id"]) for preset in presets]
    await db.execute(
        update(LLMModel)
        .where(
            LLMModel.tenant_id == tenant_id,
            LLMModel.active.is_(not active),
            tuple_(LLMModel.provider, LLMModel.model_id).in_(keys),
        )
        .values(active=active)
    )


async def seed_models(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """Add the built-in models of the configured provider and hide the other preset.

    Only built-in rows change, so models added by the tenant keep their state.
    """
    wanted, other = (
        (GROQ_MODELS, DEFAULT_MODELS) if uses_groq() else (DEFAULT_MODELS, GROQ_MODELS)
    )
    await _set_active(db, tenant_id, other, False)
    await _set_active(db, tenant_id, wanted, True)
    existing = set(
        (
            await db.execute(
                select(LLMModel.model_id).where(LLMModel.tenant_id == tenant_id)
            )
        )
        .scalars()
        .all()
    )
    for model in wanted:
        if model["model_id"] in existing:
            continue
        db.add(LLMModel(tenant_id=tenant_id, **model))
    await db.commit()


async def list_models(
    db: AsyncSession, tenant_id: uuid.UUID, active_only: bool = True
) -> list[LLMModel]:
    stmt = select(LLMModel).where(LLMModel.tenant_id == tenant_id)
    if active_only:
        stmt = stmt.where(LLMModel.active.is_(True))
    stmt = stmt.order_by(LLMModel.provider, LLMModel.name)
    return list((await db.execute(stmt)).scalars().all())


async def list_models_page(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    params: PageParams,
    active_only: bool = True,
) -> tuple[list[LLMModel], int]:
    stmt = select(LLMModel).where(LLMModel.tenant_id == tenant_id)
    if active_only:
        stmt = stmt.where(LLMModel.active.is_(True))
    stmt = stmt.order_by(LLMModel.provider, LLMModel.name)
    return await fetch_page(db, stmt, params)


async def get_model(
    db: AsyncSession, tenant_id: uuid.UUID, model_id: uuid.UUID
) -> LLMModel | None:
    stmt = select(LLMModel).where(LLMModel.id == model_id, LLMModel.tenant_id == tenant_id)
    return (await db.execute(stmt)).scalar_one_or_none()


async def get_model_by_name(
    db: AsyncSession, tenant_id: uuid.UUID, model_id_str: str
) -> LLMModel | None:
    stmt = select(LLMModel).where(
        LLMModel.model_id == model_id_str, LLMModel.tenant_id == tenant_id
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def create_model(
    db: AsyncSession, tenant_id: uuid.UUID, payload: LLMModelCreate
) -> LLMModel:
    model = LLMModel(tenant_id=tenant_id, **payload.model_dump())
    db.add(model)
    await db.commit()
    await db.refresh(model)
    return model


def estimate_cost(model: LLMModel, tokens_input: int, tokens_output: int) -> float:
    return (tokens_input / 1000.0) * model.cost_input_per_1k + (
        tokens_output / 1000.0
    ) * model.cost_output_per_1k
