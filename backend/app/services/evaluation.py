from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.entities import (
    EvalDataset,
    EvalItem,
    EvalResult,
    EvalRun,
    Evaluator,
    EvaluatorVersion,
)
from app.services import evaluators, providers
from app.services.models import estimate_cost, get_model

logger = logging.getLogger("aether.evaluation")


def dataset_hash(items: list[EvalItem]) -> str:
    payload = [
        {
            "id": str(item.id),
            "input": item.input,
            "expected": item.expected,
        }
        for item in sorted(items, key=lambda item: str(item.id))
    ]
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


async def _load_items(
    db: AsyncSession, tenant_id: uuid.UUID, dataset_id: uuid.UUID
) -> list[EvalItem]:
    return list(
        (
            await db.execute(
                select(EvalItem).where(
                    EvalItem.dataset_id == dataset_id, EvalItem.tenant_id == tenant_id
                )
            )
        )
        .scalars()
        .all()
    )


async def refresh_dataset_hash(
    db: AsyncSession, tenant_id: uuid.UUID, dataset: EvalDataset
) -> str:
    items = await _load_items(db, tenant_id, dataset.id)
    dataset.content_hash = dataset_hash(items)
    dataset.version = dataset.version + 1
    return dataset.content_hash


async def create_run(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    dataset_id: uuid.UUID,
    model_id: uuid.UUID | None,
    evaluator_name: str = "contains",
    evaluator_version: int | None = None,
    seed: int = 0,
    temperature: float = 0.0,
    config: dict[str, Any] | None = None,
) -> EvalRun:
    dataset = (
        await db.execute(
            select(EvalDataset).where(
                EvalDataset.id == dataset_id, EvalDataset.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()
    if dataset is None:
        raise ValueError("dataset not found for tenant")
    if model_id is not None and await get_model(db, tenant_id, model_id) is None:
        raise ValueError("model not found for tenant")

    try:
        _evaluator, version = await evaluators.ensure_builtin_version(
            db, tenant_id, evaluator_name, evaluator_version
        )
    except ValueError as exc:
        raise ValueError(str(exc)) from exc

    items = await _load_items(db, tenant_id, dataset_id)
    run = EvalRun(
        tenant_id=tenant_id,
        dataset_id=dataset_id,
        model_id=model_id,
        evaluator_version_id=version.id,
        dataset_hash=dataset_hash(items),
        status="pending",
        config={
            "evaluator": evaluator_name,
            "evaluator_version": version.version,
            "seed": seed,
            "temperature": temperature,
            **(config or {}),
        },
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)
    return run


async def _resolve_evaluator(
    db: AsyncSession, tenant_id: uuid.UUID, run: EvalRun
) -> tuple[str, dict[str, Any], int, str | None, uuid.UUID]:
    if run.evaluator_version_id is not None:
        version = (
            await db.execute(
                select(EvaluatorVersion).where(
                    EvaluatorVersion.id == run.evaluator_version_id,
                    EvaluatorVersion.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if version is not None:
            evaluator = (
                await db.execute(
                    select(Evaluator).where(
                        Evaluator.id == version.evaluator_id,
                        Evaluator.tenant_id == tenant_id,
                    )
                )
            ).scalar_one_or_none()
            if evaluator is not None:
                return (
                    evaluator.name,
                    version.config,
                    version.version,
                    evaluator.kind,
                    version.id,
                )
    name = str(run.config.get("evaluator", "contains"))
    version_number = int(run.config.get("evaluator_version", 1))
    evaluator, version = await evaluators.ensure_builtin_version(
        db, tenant_id, name, version_number
    )
    return evaluator.name, version.config, version.version, evaluator.kind, version.id


async def run_eval(db: AsyncSession, tenant_id: uuid.UUID, run_id: uuid.UUID) -> EvalRun:
    run = (
        await db.execute(
            select(EvalRun).where(EvalRun.id == run_id, EvalRun.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    if run is None:
        raise ValueError("run not found")

    run.status = "running"
    await db.commit()

    items = await _load_items(db, tenant_id, run.dataset_id)
    current_hash = dataset_hash(items)
    if run.dataset_hash is not None and current_hash != run.dataset_hash:
        run.status = "failed"
        run.metrics = {
            "error": "dataset content changed after the run was created",
            "expected_dataset_hash": run.dataset_hash,
            "current_dataset_hash": current_hash,
        }
        run.completed_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(run)
        return run

    if not items:
        run.status = "failed"
        run.metrics = {"error": "dataset has no items", "dataset_hash": current_hash}
        run.completed_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(run)
        return run

    (
        evaluator_name,
        eval_config,
        eval_version,
        evaluator_kind,
        evaluator_version_id,
    ) = await _resolve_evaluator(db, tenant_id, run)
    if run.evaluator_version_id is None:
        run.evaluator_version_id = evaluator_version_id
    threshold = float(eval_config.get("threshold", 1.0))
    seed = int(run.config.get("seed", 0))
    temperature = float(run.config.get("temperature", 0.0))

    model = await get_model(db, tenant_id, run.model_id) if run.model_id else None
    model_id_str = model.model_id if model else settings.default_llm_model

    await db.execute(delete(EvalResult).where(EvalResult.run_id == run.id))
    await db.flush()

    scores: list[float] = []
    correct = 0
    errors = 0
    total_tokens = 0
    total_cost = 0.0
    simulation = False

    for item in items:
        prompt = str(item.input.get("prompt") or item.input.get("question") or item.input)
        expected = evaluators.expected_answer(item.expected)
        if expected is None:
            errors += 1
            db.add(
                EvalResult(
                    tenant_id=tenant_id,
                    run_id=run.id,
                    item_id=item.id,
                    evaluator_version_id=evaluator_version_id,
                    score=0.0,
                    passed=False,
                    error="item has no expected.answer; it cannot be scored",
                    details={"method": evaluator_name},
                )
            )
            continue

        try:
            completion = await providers.complete(
                model_id_str, prompt, temperature=temperature, seed=seed
            )
        except Exception as exc:
            errors += 1
            logger.warning(
                "eval provider call failed",
                extra={"run_id": str(run.id), "model": model_id_str},
            )
            db.add(
                EvalResult(
                    tenant_id=tenant_id,
                    run_id=run.id,
                    item_id=item.id,
                    evaluator_version_id=evaluator_version_id,
                    score=0.0,
                    passed=False,
                    error=f"provider error: {type(exc).__name__}",
                    details={"method": evaluator_name},
                )
            )
            continue

        simulation = simulation or completion.simulation
        total_tokens += completion.tokens_input + completion.tokens_output
        if model:
            total_cost += estimate_cost(
                model, completion.tokens_input, completion.tokens_output
            )

        try:
            outcome = await evaluators.evaluate(
                evaluator_name, completion.text, expected, eval_config, model_id_str
            )
        except Exception as exc:
            errors += 1
            db.add(
                EvalResult(
                    tenant_id=tenant_id,
                    run_id=run.id,
                    item_id=item.id,
                    evaluator_version_id=evaluator_version_id,
                    score=0.0,
                    passed=False,
                    error=f"evaluator error: {type(exc).__name__}: {exc}",
                    details={"method": evaluator_name},
                )
            )
            continue

        passed = outcome.score >= threshold
        scores.append(outcome.score)
        if passed:
            correct += 1
        details = {
            **outcome.details,
            "output_chars": len(completion.text),
            "output_preview": completion.text[:300],
            "simulation": completion.simulation,
        }
        db.add(
            EvalResult(
                tenant_id=tenant_id,
                run_id=run.id,
                item_id=item.id,
                evaluator_version_id=run.evaluator_version_id,
                score=outcome.score,
                passed=passed,
                confidence=outcome.confidence,
                details=details,
            )
        )

    scored = len(scores)
    score_mean = sum(scores) / scored if scored else 0.0
    accuracy = correct / scored if scored else 0.0
    ci_low, ci_high = evaluators.bootstrap_mean_ci(scores, seed)
    run.metrics = {
        "score_mean": round(score_mean, 6),
        "accuracy": round(accuracy, 4),
        "score_ci95_low": ci_low,
        "score_ci95_high": ci_high,
        "confidence_method": "seeded bootstrap, 1000 resamples",
        "samples": len(items),
        "scored": scored,
        "correct": correct,
        "errors": errors,
        "error_rate": round(errors / len(items), 4),
        "coverage": round(scored / len(items), 4),
        "total_tokens": total_tokens,
        "total_cost_usd": round(total_cost, 6),
        "simulation": simulation,
        "evaluator": evaluator_name,
        "evaluator_kind": evaluator_kind,
        "evaluator_version": eval_version,
        "dataset_hash": current_hash,
        "seed": seed,
        "temperature": temperature,
        "limitations": (
            "Deterministic/reference metrics only unless the judge evaluator is selected. "
            "The judge must be calibrated against a labelled set before its scores are trusted."
        ),
    }
    run.status = "completed" if scored else "failed"
    run.completed_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(run)
    return run


async def list_results(
    db: AsyncSession, tenant_id: uuid.UUID, run_id: uuid.UUID
) -> list[EvalResult]:
    return list(
        (
            await db.execute(
                select(EvalResult)
                .where(EvalResult.run_id == run_id, EvalResult.tenant_id == tenant_id)
                .order_by(EvalResult.created_at)
            )
        )
        .scalars()
        .all()
    )
