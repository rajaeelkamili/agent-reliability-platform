from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import LLMModel, RoutingDecision
from app.services.models import list_models, estimate_cost
from app.schemas.routing import RoutingRequest


QUALITY = {
    "gpt-4o": 0.92,
    "gpt-4.1": 0.94,
    "gpt-4o-mini": 0.82,
    "claude-3-5-sonnet-20241022": 0.93,
    "claude-3-5-haiku-20241022": 0.78,
    "gemini-2.0-flash": 0.85,
    "llama-3.3-70b": 0.80,
}


def _latency_estimate(model: LLMModel) -> float:
    tags = set(model.tags or [])
    if "fast" in tags or "cheap" in tags:
        return 350.0
    if "flagship" in tags:
        return 1100.0
    return 700.0


def _quality(model: LLMModel) -> float:
    return QUALITY.get(model.model_id, 0.8)


async def route(db: AsyncSession, req: RoutingRequest) -> RoutingDecision:
    models = await list_models(db, active_only=True)
    constraints = req.constraints or {}
    max_cost = constraints.get("max_cost_usd")
    max_latency = constraints.get("max_latency_ms")
    min_quality = constraints.get("min_quality", 0.0)
    needs_vision = bool(constraints.get("vision", False))
    needs_tools = bool(constraints.get("tools", True))

    assumed_in, assumed_out = 1000, 500
    candidates = []
    for m in models:
        if needs_vision and not m.supports_vision:
            continue
        if needs_tools and not m.supports_tools:
            continue
        q = _quality(m)
        if q < min_quality:
            continue
        cost = estimate_cost(m, assumed_in, assumed_out)
        lat = _latency_estimate(m)
        if max_cost is not None and cost > max_cost:
            continue
        if max_latency is not None and lat > max_latency:
            continue
        # normalized
        norm_cost = min(cost / 0.05, 1.0)
        norm_lat = min(lat / 2000.0, 1.0)
        score = q - 0.25 * norm_cost - 0.15 * norm_lat
        candidates.append((score, m, cost, lat, q))

    if not candidates:
        # relax constraints
        for m in models:
            cost = estimate_cost(m, assumed_in, assumed_out)
            lat = _latency_estimate(m)
            q = _quality(m)
            candidates.append((q, m, cost, lat, q))

    candidates.sort(key=lambda x: x[0], reverse=True)
    best = candidates[0]
    _, model, cost, lat, q = best

    # simple reason text
    reason = (
        f"Selected {model.name} (quality={q:.2f}, est. cost ${cost:.4f}/req, "
        f"est. latency {lat:.0f}ms) among {len(candidates)} candidates."
    )

    decision = RoutingDecision(
        task=req.task,
        constraints=constraints,
        chosen_model_id=model.id,
        reason=reason,
        estimated_cost_usd=cost,
        estimated_latency_ms=lat,
    )
    db.add(decision)
    await db.commit()
    await db.refresh(decision)
    return decision


async def list_decisions(db: AsyncSession, limit: int = 50) -> list[RoutingDecision]:
    res = await db.execute(select(RoutingDecision).order_by(RoutingDecision.created_at.desc()).limit(limit))
    return list(res.scalars().all())
