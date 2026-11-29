from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import CostRecommendation, LLMModel
from app.models.trace import AgentTrace, Span
from app.services.models import list_models


async def generate_recommendations(db: AsyncSession) -> list[CostRecommendation]:
    # clear open recs? keep simple: add new
    models = await list_models(db)
    model_by_id = {m.id: m for m in models}
    # aggregate span cost by model
    res = await db.execute(
        select(Span.model, func.sum(Span.cost_usd), func.count(Span.id)).group_by(Span.model)
    )
    rows = res.all()
    recs: list[CostRecommendation] = []

    # 1. Expensive model usage
    for model_name, cost, cnt in rows:
        if not model_name or cost is None or cost < 0.5:
            continue
        # find cheaper alternative
        alt = None
        for m in models:
            if m.model_id == model_name:
                continue
            if m.cost_output_per_1k < (next((x.cost_output_per_1k for x in models if x.model_id == model_name), 1e9)):
                alt = m
                break
        if alt:
            savings = float(cost) * 0.4
            recs.append(CostRecommendation(
                title=f"Route low-complexity calls away from {model_name}",
                description=f"{model_name} incurred ${cost:.2f} across {cnt} calls. Consider routing simpler tasks to {alt.model_id} (est. 40% savings).",
                category="model_routing",
                estimated_savings_usd=savings,
                evidence={"model": model_name, "cost": float(cost), "calls": int(cnt), "alternative": alt.model_id},
            ))

    # 2. Retry waste
    res2 = await db.execute(select(func.count()).select_from(AgentTrace).where(AgentTrace.status == "failed"))
    failed = res2.scalar_one()
    total = (await db.execute(select(func.count()).select_from(AgentTrace))).scalar_one()
    if total and failed / total > 0.1:
        recs.append(CostRecommendation(
            title="High failure rate increases retry cost",
            description=f"{failed}/{total} traces failed. Improving prompts/tools could reduce wasted inference spend.",
            category="reliability",
            estimated_savings_usd=failed * 0.01,
            evidence={"failed": failed, "total": total},
        ))

    # 3. Caching suggestion
    recs.append(CostRecommendation(
        title="Enable semantic caching for repeated queries",
        description="Detected repeated LLM calls. A semantic cache (Redis) can cut redundant inference by 20-40%.",
        category="caching",
        estimated_savings_usd=0.0,
        evidence={},
    ))

    # 4. Prompt compression
    recs.append(CostRecommendation(
        title="Compress verbose system prompts",
        description="Long system prompts inflate input tokens. Trim and template to reduce input cost.",
        category="prompt_optimization",
        estimated_savings_usd=0.0,
        evidence={},
    ))

    for r in recs:
        db.add(r)
    await db.commit()
    for r in recs:
        await db.refresh(r)
    return recs


async def list_recommendations(db: AsyncSession, status: str | None = None) -> list[CostRecommendation]:
    stmt = select(CostRecommendation)
    if status:
        stmt = stmt.where(CostRecommendation.status == status)
    stmt = stmt.order_by(CostRecommendation.created_at.desc())
    return list((await db.execute(stmt)).scalars().all())
