from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PageParams, fetch_page
from app.models.entities import BenchmarkResult, BenchmarkRun, LLMModel, RoutingDecision
from app.schemas.routing import RoutingRequest
from app.services import governance
from app.services.models import estimate_cost, list_models

POLICY_VERSION = "routing-v2"

# Policy preferences, not measured values. They are stored with every decision so a
# past score can be recomputed. Changing one requires a new POLICY_VERSION.
SCORE_POLICY: dict[str, float] = {
    "cost_weight": 0.25,
    "latency_weight": 0.15,
    "cost_reference_usd": 0.05,
    "latency_reference_ms": 2000.0,
    "unmeasured_quality": 0.5,
}


def _latency_estimate(model: LLMModel, measured_p50: float | None) -> tuple[float, str]:
    if measured_p50 is not None:
        return measured_p50, "benchmark_p50"
    tags = set(model.tags or [])
    if "fast" in tags or "cheap" in tags:
        return 350.0, "tag_heuristic"
    if "flagship" in tags:
        return 1100.0, "tag_heuristic"
    return 700.0, "tag_heuristic"


async def _measured_quality(
    db: AsyncSession, tenant_id: uuid.UUID
) -> dict[uuid.UUID, float]:
    """Latest accuracy per model from real provider calls; simulations are not evidence."""
    rows = await db.execute(
        select(BenchmarkResult.model_id, BenchmarkResult.accuracy)
        .join(BenchmarkRun, BenchmarkRun.id == BenchmarkResult.run_id)
        .where(
            BenchmarkResult.tenant_id == tenant_id,
            BenchmarkRun.status == "completed",
            BenchmarkResult.simulation.is_(False),
            BenchmarkResult.accuracy.is_not(None),
        )
        .order_by(BenchmarkResult.created_at.desc())
    )
    measured: dict[uuid.UUID, float] = {}
    for model_id, accuracy in rows.all():
        if accuracy is not None:
            measured.setdefault(model_id, float(accuracy))
    return measured


async def _measured_latency(
    db: AsyncSession, tenant_id: uuid.UUID
) -> dict[uuid.UUID, float]:
    rows = await db.execute(
        select(BenchmarkResult.model_id, BenchmarkResult.latency_ms_p50)
        .join(BenchmarkRun, BenchmarkRun.id == BenchmarkResult.run_id)
        .where(
            BenchmarkResult.tenant_id == tenant_id,
            BenchmarkRun.status == "completed",
            BenchmarkResult.simulation.is_(False),
            BenchmarkResult.latency_ms_p50.is_not(None),
        )
        .order_by(BenchmarkResult.created_at.desc())
    )
    measured: dict[uuid.UUID, float] = {}
    for model_id, latency in rows.all():
        if latency is not None:
            measured.setdefault(model_id, float(latency))
    return measured


async def route(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    req: RoutingRequest,
    project_id: uuid.UUID | None = None,
) -> RoutingDecision:
    models = await list_models(db, tenant_id, active_only=True)
    budget_breach = await governance.hard_stop_breach(
        db, tenant_id, project_id, req.agent_name
    )
    constraints = req.constraints or {}
    max_cost = constraints.get("max_cost_usd")
    max_latency = constraints.get("max_latency_ms")
    min_quality = constraints.get("min_quality")
    needs_vision = bool(constraints.get("vision", False))
    needs_tools = bool(constraints.get("tools", False))
    context_tokens = int(constraints.get("context_tokens", 1000))
    output_tokens = int(constraints.get("output_tokens", 500))

    measured_quality = await _measured_quality(db, tenant_id)
    measured_latency = await _measured_latency(db, tenant_id)

    candidates: list[dict[str, Any]] = []
    for model in models:
        reasons: list[str] = []
        if needs_vision and not model.supports_vision:
            reasons.append("vision not supported")
        if needs_tools and not model.supports_tools:
            reasons.append("tool calls not supported")
        if context_tokens > model.context_window:
            reasons.append("context window exceeded")

        quality = measured_quality.get(model.id)
        if min_quality is not None:
            if quality is None:
                reasons.append("quality floor set but no measured quality")
            elif quality < float(min_quality):
                reasons.append(f"quality {quality:.3f} below floor {float(min_quality):.3f}")

        cost = estimate_cost(model, context_tokens, output_tokens)
        if max_cost is not None and cost > float(max_cost):
            reasons.append(f"estimated cost {cost:.5f} above limit {float(max_cost):.5f}")

        latency, latency_source = _latency_estimate(model, measured_latency.get(model.id))
        if max_latency is not None and latency > float(max_latency):
            reasons.append(
                f"estimated latency {latency:.0f}ms above limit {float(max_latency):.0f}ms"
            )

        quality_for_score = (
            quality if quality is not None else SCORE_POLICY["unmeasured_quality"]
        )
        normalized_cost = min(cost / SCORE_POLICY["cost_reference_usd"], 1.0)
        normalized_latency = min(latency / SCORE_POLICY["latency_reference_ms"], 1.0)
        score = (
            quality_for_score
            - SCORE_POLICY["cost_weight"] * normalized_cost
            - SCORE_POLICY["latency_weight"] * normalized_latency
        )

        candidates.append(
            {
                "model_id": str(model.id),
                "model": model.model_id,
                "eligible": not reasons,
                "reasons": reasons,
                "quality": quality,
                "quality_source": "benchmark" if quality is not None else "unmeasured",
                "estimated_cost_usd": round(cost, 6),
                "estimated_latency_ms": round(latency, 2),
                "latency_source": latency_source,
                "score": round(score, 4),
            }
        )

    if budget_breach is not None:
        for candidate in candidates:
            candidate["eligible"] = False
            candidate["reasons"].append(
                f"hard budget '{budget_breach['name']}' exceeded "
                f"({budget_breach['spend_usd']:.4f} USD of {budget_breach['limit_usd']:.4f})"
            )

    eligible = [candidate for candidate in candidates if candidate["eligible"]]
    eligible.sort(key=lambda candidate: candidate["score"], reverse=True)

    if not eligible:
        if budget_breach is not None:
            reason = (
                f"Hard budget '{budget_breach['name']}' is exceeded; routing is blocked until "
                "the budget is raised or the period resets. Constraints were not relaxed."
            )
        else:
            reason = (
                "No model satisfies the supplied constraints. Constraints were not relaxed."
            )
        evidence: dict[str, Any] = {
            "candidates": candidates,
            "constraint_relaxation": "none",
            "score_policy": SCORE_POLICY,
        }
        if budget_breach is not None:
            evidence["budget"] = budget_breach
        decision = RoutingDecision(
            tenant_id=tenant_id,
            task=req.task,
            constraints=constraints,
            chosen_model_id=None,
            reason=reason,
            policy_version=POLICY_VERSION,
            evidence=evidence,
        )
    else:
        best = eligible[0]
        chosen = next(model for model in models if str(model.id) == best["model_id"])
        reason = (
            f"Selected {chosen.name} because it satisfies all constraints and has the highest "
            f"score ({best['score']:.4f}). Quality source: {best['quality_source']}; "
            f"latency source: {best['latency_source']}."
        )
        decision = RoutingDecision(
            tenant_id=tenant_id,
            task=req.task,
            constraints=constraints,
            chosen_model_id=chosen.id,
            reason=reason,
            estimated_cost_usd=best["estimated_cost_usd"],
            estimated_latency_ms=best["estimated_latency_ms"],
            policy_version=POLICY_VERSION,
            evidence={
                "candidates": candidates,
                "selected": best,
                "constraint_relaxation": "none",
                "score_policy": SCORE_POLICY,
            },
        )

    db.add(decision)
    await db.commit()
    await db.refresh(decision)
    return decision


async def list_decisions(
    db: AsyncSession, tenant_id: uuid.UUID, limit: int = 50
) -> list[RoutingDecision]:
    stmt = (
        select(RoutingDecision)
        .where(RoutingDecision.tenant_id == tenant_id)
        .order_by(RoutingDecision.created_at.desc())
        .limit(limit)
    )
    return list((await db.execute(stmt)).scalars().all())


async def list_decisions_page(
    db: AsyncSession, tenant_id: uuid.UUID, params: PageParams
) -> tuple[list[RoutingDecision], int]:
    stmt = (
        select(RoutingDecision)
        .where(RoutingDecision.tenant_id == tenant_id)
        .order_by(RoutingDecision.created_at.desc())
    )
    return await fetch_page(db, stmt, params)
