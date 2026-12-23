from __future__ import annotations

import hashlib
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.entities import (
    DatasetVersion,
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


@dataclass(frozen=True)
class SnapshotItem:
    """Item shape read from an immutable dataset snapshot."""

    id: uuid.UUID
    input: dict[str, Any]
    expected: dict[str, Any] | None
    metadata_: dict[str, Any]


def dataset_hash(items: list[Any]) -> str:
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


async def snapshot_dataset(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    dataset: EvalDataset,
    *,
    created_by: str | None = None,
) -> DatasetVersion:
    """Return an immutable snapshot of the dataset's current content.

    A version is created for each distinct content hash. Re-snapshotting unchanged
    content returns the existing version, so repeated runs reuse one snapshot.
    """
    items = await _load_items(db, tenant_id, dataset.id)
    digest = dataset_hash(items)
    existing = (
        await db.execute(
            select(DatasetVersion)
            .where(
                DatasetVersion.tenant_id == tenant_id,
                DatasetVersion.dataset_id == dataset.id,
                DatasetVersion.content_hash == digest,
            )
            .order_by(DatasetVersion.version.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    current = await db.scalar(
        select(func.max(DatasetVersion.version)).where(
            DatasetVersion.tenant_id == tenant_id,
            DatasetVersion.dataset_id == dataset.id,
        )
    )
    payload = [
        {
            "id": str(item.id),
            "input": item.input,
            "expected": item.expected,
            "metadata": item.metadata_,
        }
        for item in sorted(items, key=lambda item: str(item.id))
    ]
    version = DatasetVersion(
        tenant_id=tenant_id,
        dataset_id=dataset.id,
        version=int(current or 0) + 1,
        content_hash=digest,
        item_count=len(payload),
        snapshot=payload,
        created_by=created_by,
    )
    db.add(version)
    await db.flush()

    # Keep the dataset's published hash/version aligned with the newest snapshot.
    dataset.content_hash = digest
    dataset.version = version.version
    return version


def snapshot_items(version: DatasetVersion) -> list[SnapshotItem]:
    return [
        SnapshotItem(
            id=uuid.UUID(str(entry["id"])),
            input=entry.get("input") or {},
            expected=entry.get("expected"),
            metadata_=entry.get("metadata") or {},
        )
        for entry in version.snapshot
    ]


async def get_dataset_version(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    dataset_id: uuid.UUID,
    version_id: uuid.UUID,
) -> DatasetVersion | None:
    return (
        await db.execute(
            select(DatasetVersion).where(
                DatasetVersion.id == version_id,
                DatasetVersion.dataset_id == dataset_id,
                DatasetVersion.tenant_id == tenant_id,
            )
        )
    ).scalar_one_or_none()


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
    dataset_version_id: uuid.UUID | None = None,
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

    if dataset_version_id is not None:
        dataset_version = await get_dataset_version(
            db, tenant_id, dataset_id, dataset_version_id
        )
        if dataset_version is None:
            raise ValueError("dataset version not found for tenant")
    else:
        dataset_version = await snapshot_dataset(db, tenant_id, dataset)

    run = EvalRun(
        tenant_id=tenant_id,
        dataset_id=dataset_id,
        dataset_version_id=dataset_version.id,
        model_id=model_id,
        evaluator_version_id=version.id,
        dataset_hash=dataset_version.content_hash,
        status="pending",
        config={
            "evaluator": evaluator_name,
            "evaluator_version": version.version,
            "dataset_version": dataset_version.version,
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
) -> tuple[str, dict[str, Any], int, str | None, uuid.UUID, dict[str, Any]]:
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
                    version.calibration or {},
                )
    name = str(run.config.get("evaluator", "contains"))
    version_number = int(run.config.get("evaluator_version", 1))
    evaluator, version = await evaluators.ensure_builtin_version(
        db, tenant_id, name, version_number
    )
    return (
        evaluator.name,
        version.config,
        version.version,
        evaluator.kind,
        version.id,
        version.calibration or {},
    )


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

    dataset_version_number: int | None = None
    items: list[SnapshotItem] | list[EvalItem]
    if run.dataset_version_id is not None:
        version = await get_dataset_version(
            db, tenant_id, run.dataset_id, run.dataset_version_id
        )
        if version is None:
            run.status = "failed"
            run.metrics = {
                "error": "dataset version pinned by this run no longer exists",
                "dataset_version_id": str(run.dataset_version_id),
            }
            run.completed_at = datetime.now(UTC)
            await db.commit()
            await db.refresh(run)
            return run
        items = snapshot_items(version)
        current_hash = version.content_hash
        dataset_version_number = version.version
    else:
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
        calibration,
    ) = await _resolve_evaluator(db, tenant_id, run)
    if run.evaluator_version_id is None:
        run.evaluator_version_id = evaluator_version_id
    if (
        evaluator_kind == "judge" or evaluator_name == "judge"
    ) and not evaluators.judge_calibrated(calibration):
        run.status = "failed"
        run.metrics = {
            "error": (
                "judge evaluator is not calibrated for the current judge model; "
                "POST /api/v1/evaluations/evaluators/{evaluator_id}/versions/"
                "{version_id}/calibrate before running it"
            ),
            "evaluator": evaluator_name,
            "evaluator_kind": evaluator_kind,
            "evaluator_version": eval_version,
            "evaluator_calibration": calibration,
        }
        run.completed_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(run)
        return run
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
        if expected is None and evaluators.reference_required(evaluator_name):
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
                evaluator_name,
                completion.text,
                expected or "",
                eval_config,
                model_id_str,
                item_input=item.input,
                item_metadata=item.metadata_,
                expected_payload=item.expected,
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
        "evaluator_calibration": calibration if evaluator_kind == "judge" else {},
        "dataset_hash": current_hash,
        "dataset_version": dataset_version_number,
        "dataset_version_id": (
            str(run.dataset_version_id) if run.dataset_version_id is not None else None
        ),
        "seed": seed,
        "temperature": temperature,
        "limitations": (
            "Reference and heuristic metrics are deterministic given the dataset and outputs. "
            "Judge scores are only trusted when evaluator_calibration.calibrated is true; "
            "calibrate the judge version against a labelled sample first."
        ),
    }
    run.status = "completed" if scored else "failed"
    run.completed_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(run)
    return run


def _calibration_candidate(item_input: dict[str, Any]) -> str | None:
    for key in ("answer", "output", "response", "candidate"):
        value = item_input.get(key)
        if value is not None and str(value).strip():
            return str(value)
    return None


def _calibration_label(
    expected: dict[str, Any] | None, metadata: dict[str, Any] | None
) -> bool | None:
    raw: Any = None
    if expected and "label" in expected:
        raw = expected["label"]
    elif metadata and "label" in metadata:
        raw = metadata["label"]
    if raw is None:
        return None
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, int | float):
        return raw != 0
    if isinstance(raw, str):
        normalized = raw.strip().lower()
        if normalized in {"1", "true", "yes", "pass", "positive", "good"}:
            return True
        if normalized in {"0", "false", "no", "fail", "negative", "bad"}:
            return False
    return None


async def calibrate_version(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    evaluator: Evaluator,
    version: EvaluatorVersion,
    dataset: EvalDataset,
    model_id: uuid.UUID | None = None,
    min_samples: int | None = None,
) -> dict[str, Any]:
    eval_config = dict(version.config)
    effective_threshold = float(eval_config.get("threshold", 0.5))
    effective_min = int(
        min_samples
        if min_samples is not None
        else eval_config.get("calibration_min_samples", 10)
    )
    model = await get_model(db, tenant_id, model_id) if model_id else None
    model_id_str = model.model_id if model else settings.default_llm_model

    items = await _load_items(db, tenant_id, dataset.id)
    true_positive = false_positive = true_negative = false_negative = 0
    scored = 0
    skipped = 0
    errors = 0
    simulation = False

    for item in items:
        candidate = _calibration_candidate(item.input or {})
        reference = evaluators.expected_answer(item.expected)
        label = _calibration_label(item.expected, item.metadata_ or {})
        if candidate is None or reference is None or label is None:
            skipped += 1
            continue
        try:
            outcome = await evaluators.evaluate(
                evaluator.name,
                candidate,
                reference,
                eval_config,
                model_id_str,
                item_input=item.input,
                item_metadata=item.metadata_,
                expected_payload=item.expected,
            )
        except Exception as exc:
            errors += 1
            logger.warning(
                "evaluator calibration item failed",
                extra={
                    "evaluator": evaluator.name,
                    "version": version.version,
                    "error": type(exc).__name__,
                },
            )
            continue
        simulation = simulation or bool(outcome.details.get("simulation"))
        predicted = outcome.score >= effective_threshold
        scored += 1
        if predicted and label:
            true_positive += 1
        elif predicted and not label:
            false_positive += 1
        elif not predicted and label:
            false_negative += 1
        else:
            true_negative += 1

    total = true_positive + false_positive + true_negative + false_negative
    agreement = (true_positive + true_negative) / total if total else 0.0
    precision = (
        true_positive / (true_positive + false_positive)
        if true_positive + false_positive
        else 0.0
    )
    recall = (
        true_positive / (true_positive + false_negative)
        if true_positive + false_negative
        else 0.0
    )
    f1 = 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
    calibrated = scored >= effective_min and errors == 0

    summary = {
        "calibrated": calibrated,
        "evaluator": evaluator.name,
        "evaluator_version": version.version,
        "dataset_id": str(dataset.id),
        "dataset_hash": dataset_hash(items),
        "dataset_version": dataset.version,
        "threshold": effective_threshold,
        "min_samples": effective_min,
        "samples": len(items),
        "scored": scored,
        "skipped": skipped,
        "errors": errors,
        "agreement": round(agreement, 6),
        "precision": round(precision, 6),
        "recall": round(recall, 6),
        "f1": round(f1, 6),
        "confusion": {
            "true_positive": true_positive,
            "false_positive": false_positive,
            "true_negative": true_negative,
            "false_negative": false_negative,
        },
        "model": evaluators.judge_model(model_id_str),
        "simulation": simulation,
        "calibrated_at": datetime.now(UTC).isoformat(),
    }
    version.calibration = summary
    await db.commit()
    await db.refresh(version)
    return summary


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
