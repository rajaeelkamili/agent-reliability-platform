from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import LLMModel
from app.schemas.models import LLMModelCreate


DEFAULT_MODELS = [
    {"name": "GPT-4o", "provider": "openai", "model_id": "gpt-4o", "context_window": 128000, "cost_input_per_1k": 0.0025, "cost_output_per_1k": 0.01, "supports_vision": True, "tags": ["flagship", "vision"]},
    {"name": "GPT-4o mini", "provider": "openai", "model_id": "gpt-4o-mini", "context_window": 128000, "cost_input_per_1k": 0.00015, "cost_output_per_1k": 0.0006, "tags": ["cheap", "fast"]},
    {"name": "GPT-4.1", "provider": "openai", "model_id": "gpt-4.1", "context_window": 1000000, "cost_input_per_1k": 0.002, "cost_output_per_1k": 0.008, "supports_vision": True, "tags": ["flagship"]},
    {"name": "Claude 3.5 Sonnet", "provider": "anthropic", "model_id": "claude-3-5-sonnet-20241022", "context_window": 200000, "cost_input_per_1k": 0.003, "cost_output_per_1k": 0.015, "supports_vision": True, "tags": ["flagship"]},
    {"name": "Claude 3.5 Haiku", "provider": "anthropic", "model_id": "claude-3-5-haiku-20241022", "context_window": 200000, "cost_input_per_1k": 0.0008, "cost_output_per_1k": 0.004, "tags": ["cheap", "fast"]},
    {"name": "Gemini 2.0 Flash", "provider": "google", "model_id": "gemini-2.0-flash", "context_window": 1000000, "cost_input_per_1k": 0.0001, "cost_output_per_1k": 0.0004, "supports_vision": True, "tags": ["cheap", "fast", "vision"]},
    {"name": "Llama 3.3 70B", "provider": "meta", "model_id": "llama-3.3-70b", "context_window": 128000, "cost_input_per_1k": 0.0006, "cost_output_per_1k": 0.0006, "tags": ["open", "cheap"]},
]


async def seed_models(db: AsyncSession) -> None:
    existing = set((await db.execute(select(LLMModel.model_id))).scalars().all())
    for m in DEFAULT_MODELS:
        if m["model_id"] in existing:
            continue
        db.add(LLMModel(**m))
    await db.commit()


async def list_models(db: AsyncSession, active_only: bool = True) -> list[LLMModel]:
    stmt = select(LLMModel)
    if active_only:
        stmt = stmt.where(LLMModel.active.is_(True))
    stmt = stmt.order_by(LLMModel.provider, LLMModel.name)
    return list((await db.execute(stmt)).scalars().all())


async def get_model(db: AsyncSession, model_id: uuid.UUID) -> LLMModel | None:
    return await db.get(LLMModel, model_id)


async def get_model_by_name(db: AsyncSession, model_id_str: str) -> LLMModel | None:
    res = await db.execute(select(LLMModel).where(LLMModel.model_id == model_id_str))
    return res.scalar_one_or_none()


async def create_model(db: AsyncSession, payload: LLMModelCreate) -> LLMModel:
    model = LLMModel(**payload.model_dump())
    db.add(model)
    await db.commit()
    await db.refresh(model)
    return model


def estimate_cost(model: LLMModel, tokens_input: int, tokens_output: int) -> float:
    return (tokens_input / 1000.0) * model.cost_input_per_1k + (tokens_output / 1000.0) * model.cost_output_per_1k
