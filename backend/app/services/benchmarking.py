from __future__ import annotations

import logging
import math
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.entities import (
    BenchmarkResult,
    BenchmarkRun,
    EvalDataset,
    EvalItem,
    LLMModel,
)
from app.services import evaluators, providers
from app.services.evaluation import dataset_hash
from app.services.models import estimate_cost, get_model

logger = logging.getLogger("aether.benchmarking")


def _percentile(sorted_values: list[float], quantile: float) -> float:
    if not sorted_values:
        return 0.0
    index = max(0, min(len(sorted_values) - 1, math.ceil(quantile * len(sorted_values)) - 1))
    return sorted_values[index]


async def _load_items(
    db: AsyncSession, tenant_id: uuid.UUID, dataset_name: str
) -> tuple[EvalDataset | None, list[EvalItem]]:
    dataset = (
        await db.execute(
            select(EvalDataset).where(
                EvalDataset.name == dataset_name, EvalDataset.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()
    if dataset is None:
        return None, []
    items = list(
        (
            await db.execute(
                select(EvalItem).where(
                    EvalItem.dataset_id == dataset.id, EvalItem.tenant_id == tenant_id
                )
            )
        )
        .scalars()
        .all()
    )
    return dataset, items


async def create_run(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    name: str,
    dataset: str,
    model_ids: list[str],
    config: dict[str, Any] | None = None,
) -> BenchmarkRun:
    config = dict(config or {})
    evaluator_name = str(config.get("evaluator", "contains"))
    evaluator_version = config.get("evaluator_version")
    seed = int(config.get("seed", 0))
    temperature = float(config.get("temperature", 0.0))
    trials = max(1, int(config.get("trials", 1)))

    _evaluator, version = await evaluators.ensure_builtin_version(
        db, tenant_id, evaluator_name, evaluator_version
    )
    _dataset, items = await _load_items(db, tenant_id, dataset)

    run = BenchmarkRun(
        tenant_id=tenant_id,
        name=name,
        dataset=dataset,
        dataset_hash=dataset_hash(items) if _dataset is not None else None,
        status="pending",
        config={
            **config,
            "model_ids": model_ids,
            "evaluator": evaluator_name,
            "evaluator_version": version.version,
            "evaluator_version_id": str(version.id),
            "seed": seed,
            "temperature": temperature,
            "trials": trials,
            "provider_mode": "real" if settings.openai_api_key else "simulation",
        },
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)
    return run


async def run_benchmark(
    db: AsyncSession, tenant_id: uuid.UUID, run_id: uuid.UUID
) -> BenchmarkRun:
    run = (
        await db.execute(
            select(BenchmarkRun).where(
                BenchmarkRun.id == run_id, BenchmarkRun.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()
    if run is None:
        raise ValueError("run not found")
    run.status = "running"
    await db.commit()

    _dataset, items = await _load_items(db, tenant_id, run.dataset)
    if _dataset is None or not items:
        run.status = "failed"
        run.config = {**run.config, "error": "dataset missing or empty"}
        run.completed_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(run)
        return run

    current_hash = dataset_hash(items)
    if run.dataset_hash is not None and run.dataset_hash != current_hash:
        run.status = "failed"
        run.config = {
            **run.config,
            "error": "dataset content changed after the run was created",
            "expected_dataset_hash": run.dataset_hash,
            "current_dataset_hash": current_hash,
        }
        run.completed_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(run)
        return run

    models: list[LLMModel] = []
    for raw_model_id in run.config.get("model_ids", []):
        try:
            model = await get_model(db, tenant_id, uuid.UUID(str(raw_model_id)))
        except (ValueError, TypeError):
            model = None
        if model is not None:
            models.append(model)

    if not models:
        run.status = "failed"
        run.config = {**run.config, "error": "no models resolved for this run"}
        run.completed_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(run)
        return run

    evaluator_name = str(run.config.get("evaluator", "contains"))
    evaluator_version = int(run.config.get("evaluator_version", 1))
    _evaluator, version = await evaluators.ensure_builtin_version(
        db, tenant_id, evaluator_name, evaluator_version
    )
    if (
        _evaluator.kind == "judge" or evaluator_name == "judge"
    ) and not evaluators.judge_calibrated(version.calibration):
        run.status = "failed"
        run.config = {
            **run.config,
            "error": "judge evaluator is not calibrated; calibrate the version before benchmarking",
            "evaluator_calibration": version.calibration or {},
        }
        run.completed_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(run)
        return run
    eval_config = version.config
    threshold = float(eval_config.get("threshold", 1.0))
    seed = int(run.config.get("seed", 0))
    temperature = float(run.config.get("temperature", 0.0))
    trials = max(1, int(run.config.get("trials", 1)))

    await db.execute(delete(BenchmarkResult).where(BenchmarkResult.run_id == run.id))
    await db.flush()

    produced = 0
    for model in models:
        item_scores: dict[uuid.UUID, list[float]] = {}
        latencies: list[float] = []
        tokens_total = 0
        cost_total = 0.0
        errors = 0
        simulation = False

        for item in items:
            prompt = str(item.input.get("prompt") or item.input.get("question") or item.input)
            expected = evaluators.expected_answer(item.expected)
            if expected is None and evaluators.reference_required(evaluator_name):
                errors += 1
                continue
            for trial in range(trials):
                try:
                    completion = await providers.complete(
                        model.model_id,
                        prompt,
                        temperature=temperature,
                        seed=seed + trial,
                    )
                    outcome = await evaluators.evaluate(
                        evaluator_name,
                        completion.text,
                        expected or "",
                        eval_config,
                        model.model_id,
                        item_input=item.input,
                        item_metadata=item.metadata_,
                        expected_payload=item.expected,
                    )
                except Exception:
                    errors += 1
                    logger.warning(
                        "benchmark call failed",
                        extra={"run_id": str(run.id), "model": model.model_id},
                    )
                    continue
                simulation = simulation or completion.simulation
                tokens_total += completion.tokens_input + completion.tokens_output
                cost_total += estimate_cost(
                    model, completion.tokens_input, completion.tokens_output
                )
                latencies.append(completion.latency_ms)
                item_scores.setdefault(item.id, []).append(outcome.score)

        item_means = [
            sum(values) / len(values) for values in item_scores.values() if values
        ]
        scored_items = len(item_means)
        score_mean = sum(item_means) / scored_items if scored_items else 0.0
        accuracy = (
            sum(1 for value in item_means if value >= threshold) / scored_items
            if scored_items
            else 0.0
        )
        ci_low, ci_high = evaluators.bootstrap_mean_ci(item_means, seed)
        ordered = sorted(latencies)
        result = BenchmarkResult(
            tenant_id=tenant_id,
            run_id=run.id,
            model_id=model.id,
            accuracy=round(accuracy, 4),
            score_mean=round(score_mean, 6),
            score_ci95_low=ci_low,
            score_ci95_high=ci_high,
            latency_ms_p50=round(_percentile(ordered, 0.50), 2),
            latency_ms_p95=round(_percentile(ordered, 0.95), 2),
            latency_ms_p99=round(_percentile(ordered, 0.99), 2),
            tokens_total=tokens_total,
            cost_usd=round(cost_total, 6),
            samples=len(items),
            trials=trials,
            errors=errors,
            simulation=simulation,
            details={
                "scored_items": scored_items,
                "calls": len(latencies),
                "errors": errors,
                "error_rate": round(errors / max(1, len(items) * trials), 4),
                "coverage": round(scored_items / len(items), 4),
                "confidence_method": "seeded bootstrap over per-item mean scores",
                "evaluator": evaluator_name,
                "evaluator_version": version.version,
                "evaluator_kind": _evaluator.kind,
                "dataset_hash": current_hash,
                "seed": seed,
                "temperature": temperature,
                "trials": trials,
                "provider_mode": "real" if settings.openai_api_key else "simulation",
                "simulation": simulation,
                "note": (
                    "Percentiles are nearest-rank. Confidence intervals reflect sampling "
                    "variation across items, not provider nondeterminism."
                ),
            },
        )
        db.add(result)
        produced += 1

    run.status = "completed" if produced else "failed"
    if not produced:
        run.config = {**run.config, "error": "no results produced"}
    run.completed_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(run)
    return run
