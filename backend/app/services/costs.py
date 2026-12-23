from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PageParams, fetch_page
from app.models.entities import CostRecommendation
from app.models.trace import AgentTrace, Span
from app.services.models import list_models


async def _open_titles(db: AsyncSession, tenant_id: uuid.UUID) -> set[str]:
    rows = await db.execute(
        select(CostRecommendation.title).where(
            CostRecommendation.tenant_id == tenant_id,
            CostRecommendation.status == "open",
        )
    )
    return set(rows.scalars().all())


async def generate_recommendations(
    db: AsyncSession, tenant_id: uuid.UUID
) -> list[CostRecommendation]:
    models = await list_models(db, tenant_id)
    models_by_name = {model.model_id: model for model in models}
    existing_titles = await _open_titles(db, tenant_id)

    rows = (
        await db.execute(
            select(
                Span.model,
                func.sum(Span.cost_usd),
                func.sum(Span.tokens_input),
                func.sum(Span.tokens_output),
                func.count(Span.id),
            )
            .where(Span.tenant_id == tenant_id, Span.model.is_not(None))
            .group_by(Span.model)
        )
    ).all()

    recommendations: list[CostRecommendation] = []

    for model_name, spend, tokens_in, tokens_out, calls in rows:
        model = models_by_name.get(model_name) if model_name else None
        if model is None or spend is None or float(spend) < 0.5:
            continue

        alternatives = [
            candidate
            for candidate in models
            if candidate.id != model.id
            and candidate.cost_input_per_1k <= model.cost_input_per_1k
            and candidate.cost_output_per_1k <= model.cost_output_per_1k
        ]
        if not alternatives:
            continue
        alternative = min(
            alternatives,
            key=lambda candidate: (
                candidate.cost_input_per_1k + candidate.cost_output_per_1k
            ),
        )
        counterfactual_cost = (
            (int(tokens_in or 0) / 1000.0) * alternative.cost_input_per_1k
            + (int(tokens_out or 0) / 1000.0) * alternative.cost_output_per_1k
        )
        savings = max(0.0, float(spend) - counterfactual_cost)
        if savings <= 0:
            continue

        title = f"Route {model_name} traffic to {alternative.model_id}"
        if title in existing_titles:
            continue
        recommendations.append(
            CostRecommendation(
                tenant_id=tenant_id,
                title=title,
                description=(
                    f"{model_name} cost ${float(spend):.2f} across {int(calls)} calls. "
                    f"Replaying the same token counts at {alternative.model_id} prices would "
                    f"cost ${counterfactual_cost:.2f}. This is a price counterfactual, not a "
                    f"measured quality-equivalent result; validate with a benchmark first."
                ),
                category="model_routing",
                estimated_savings_usd=round(savings, 4),
                evidence={
                    "model": model_name,
                    "alternative": alternative.model_id,
                    "spend_usd": round(float(spend), 4),
                    "counterfactual_cost_usd": round(counterfactual_cost, 4),
                    "tokens_input": int(tokens_in or 0),
                    "tokens_output": int(tokens_out or 0),
                    "calls": int(calls),
                    "method": "price_counterfactual",
                },
            )
        )

    failed = (
        await db.execute(
            select(func.count())
            .select_from(AgentTrace)
            .where(AgentTrace.tenant_id == tenant_id, AgentTrace.status == "failed")
        )
    ).scalar_one()
    total = (
        await db.execute(
            select(func.count())
            .select_from(AgentTrace)
            .where(AgentTrace.tenant_id == tenant_id)
        )
    ).scalar_one()
    total_spend = (
        await db.execute(
            select(func.coalesce(func.sum(AgentTrace.total_cost_usd), 0.0)).where(
                AgentTrace.tenant_id == tenant_id
            )
        )
    ).scalar_one()

    if total and failed and total_spend:
        title = "Reduce failed-trace spend"
        if title not in existing_titles:
            avg_cost = float(total_spend) / int(total)
            recommendations.append(
                CostRecommendation(
                    tenant_id=tenant_id,
                    title=title,
                    description=(
                        f"{int(failed)}/{int(total)} traces failed. If failure spend could be "
                        f"avoided, the upper-bound saving is ${failed * avg_cost:.2f}. "
                        f"This assumes failed traces produce no business value."
                    ),
                    category="reliability",
                    estimated_savings_usd=round(failed * avg_cost, 4),
                    evidence={
                        "failed_traces": int(failed),
                        "total_traces": int(total),
                        "average_trace_cost_usd": round(avg_cost, 6),
                        "method": "upper_bound",
                    },
                )
            )

    for recommendation in recommendations:
        db.add(recommendation)
    await db.commit()
    for recommendation in recommendations:
        await db.refresh(recommendation)
    return recommendations


async def list_recommendations(
    db: AsyncSession, tenant_id: uuid.UUID, status: str | None = None
) -> list[CostRecommendation]:
    stmt = select(CostRecommendation).where(CostRecommendation.tenant_id == tenant_id)
    if status:
        stmt = stmt.where(CostRecommendation.status == status)
    stmt = stmt.order_by(CostRecommendation.created_at.desc())
    return list((await db.execute(stmt)).scalars().all())


async def list_recommendations_page(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    params: PageParams,
    status: str | None = None,
) -> tuple[list[CostRecommendation], int]:
    stmt = select(CostRecommendation).where(CostRecommendation.tenant_id == tenant_id)
    if status:
        stmt = stmt.where(CostRecommendation.status == status)
    stmt = stmt.order_by(CostRecommendation.created_at.desc())
    return await fetch_page(db, stmt, params)
