from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import PageParams, fetch_page
from app.models.entities import EvalDataset, Experiment, ExperimentEvent
from app.services import benchmarking, evaluators

EXPERIMENT_STATUSES = (
    "draft",
    "pending_approval",
    "approved",
    "running",
    "rolled_back",
    "completed",
    "rejected",
)


async def _dataset_name(
    db: AsyncSession, tenant_id: uuid.UUID, dataset_id: uuid.UUID
) -> str | None:
    dataset = (
        await db.execute(
            select(EvalDataset).where(
                EvalDataset.id == dataset_id, EvalDataset.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()
    return dataset.name if dataset is not None else None


async def create_experiment(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: str,
    payload: dict[str, Any],
) -> Experiment:
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ValueError("experiment name is required")
    existing = (
        await db.execute(
            select(Experiment).where(
                Experiment.tenant_id == tenant_id, Experiment.name == name
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ValueError("an experiment with that name already exists")

    experiment = Experiment(
        tenant_id=tenant_id,
        name=name,
        description=payload.get("description"),
        baseline_model_id=payload.get("baseline_model_id"),
        candidate_model_id=payload.get("candidate_model_id"),
        dataset_id=payload.get("dataset_id"),
        mode=str(payload.get("mode") or "canary"),
        traffic_percent=int(
            payload.get("traffic_percent") if payload.get("traffic_percent") is not None else 10
        ),
        metric=str(payload.get("metric") or "score_mean"),
        evaluator=str(payload.get("evaluator") or "contains"),
        min_improvement=float(
            payload.get("min_improvement") if payload.get("min_improvement") is not None else 0.0
        ),
        max_regression=float(
            payload.get("max_regression") if payload.get("max_regression") is not None else 0.0
        ),
        trials=int(payload.get("trials") if payload.get("trials") is not None else 1),
        seed=int(payload.get("seed") if payload.get("seed") is not None else 0),
        temperature=float(
            payload.get("temperature") if payload.get("temperature") is not None else 0.0
        ),
        status="draft",
        created_by=actor,
        evidence={},
    )
    db.add(experiment)
    await db.commit()
    await db.refresh(experiment)
    return experiment


async def get_experiment(
    db: AsyncSession, tenant_id: uuid.UUID, experiment_id: uuid.UUID
) -> Experiment | None:
    return (
        await db.execute(
            select(Experiment).where(
                Experiment.id == experiment_id, Experiment.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()


async def list_experiments(db: AsyncSession, tenant_id: uuid.UUID) -> list[Experiment]:
    return list(
        (
            await db.execute(
                select(Experiment).where(Experiment.tenant_id == tenant_id).order_by(
                    Experiment.created_at.desc()
                )
            )
        )
        .scalars()
        .all()
    )


async def list_experiments_page(
    db: AsyncSession, tenant_id: uuid.UUID, params: PageParams
) -> tuple[list[Experiment], int]:
    stmt = (
        select(Experiment)
        .where(Experiment.tenant_id == tenant_id)
        .order_by(Experiment.created_at.desc())
    )
    return await fetch_page(db, stmt, params)


async def add_event(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    experiment: Experiment,
    action: str,
    actor: str,
    note: str | None = None,
    payload: dict[str, Any] | None = None,
) -> ExperimentEvent:
    event = ExperimentEvent(
        tenant_id=tenant_id,
        experiment_id=experiment.id,
        action=action,
        actor=actor,
        note=note,
        payload=payload or {},
    )
    db.add(event)
    await db.commit()
    return event


async def submit(db: AsyncSession, tenant_id: uuid.UUID, exp: Experiment, actor: str) -> Experiment:
    if exp.status != "draft":
        raise HTTPException(status_code=409, detail="experiment must be in draft to be submitted")
    exp.status = "pending_approval"
    await db.commit()
    await db.refresh(exp)
    await add_event(db, tenant_id, exp, "submitted", actor)
    return exp


async def approve(
    db: AsyncSession, tenant_id: uuid.UUID, exp: Experiment, actor: str, note: str | None
) -> Experiment:
    if exp.status != "pending_approval":
        raise HTTPException(
            status_code=409, detail="experiment must be pending approval to be approved"
        )
    exp.status = "approved"
    exp.approved_by = actor
    exp.approved_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(exp)
    await add_event(
        db, tenant_id, exp, "approved", actor, note=note, payload={"approved_by": actor}
    )
    return exp


async def reject(
    db: AsyncSession, tenant_id: uuid.UUID, exp: Experiment, actor: str, note: str | None
) -> Experiment:
    if exp.status != "pending_approval":
        raise HTTPException(
            status_code=409, detail="experiment must be pending approval to be rejected"
        )
    exp.status = "rejected"
    await db.commit()
    await db.refresh(exp)
    await add_event(db, tenant_id, exp, "rejected", actor, note=note)
    return exp


async def start(db: AsyncSession, tenant_id: uuid.UUID, exp: Experiment, actor: str) -> Experiment:
    if exp.status != "approved":
        raise HTTPException(
            status_code=409, detail="experiment must be approved before it can start"
        )
    exp.status = "running"
    await db.commit()
    await db.refresh(exp)
    await add_event(
        db,
        tenant_id,
        exp,
        "started",
        actor,
        payload={"traffic_percent": exp.traffic_percent},
    )
    return exp


async def rollback(
    db: AsyncSession, tenant_id: uuid.UUID, exp: Experiment, actor: str, note: str | None
) -> Experiment:
    if exp.status not in {"running", "completed", "approved"}:
        raise HTTPException(
            status_code=409, detail="experiment must be running or approved to be rolled back"
        )
    exp.status = "rolled_back"
    await db.commit()
    await db.refresh(exp)
    await add_event(db, tenant_id, exp, "rolled_back", actor, note=note)
    return exp


async def evaluate(db: AsyncSession, tenant_id: uuid.UUID, exp: Experiment) -> Experiment:
    if exp.status != "running":
        raise HTTPException(status_code=409, detail="experiment must be running to be evaluated")

    dataset_name = await _dataset_name(
        db, tenant_id, exp.dataset_id
    ) if exp.dataset_id else None
    if not dataset_name:
        raise ValueError("experiment dataset is missing")

    evaluator_name = exp.evaluator
    _e, version = await _evaluators_for(db, tenant_id, evaluator_name)
    if (
        _e.kind == "judge" or evaluator_name == "judge"
    ) and not evaluators.judge_calibrated(version.calibration):
        raise HTTPException(
            status_code=409,
            detail="judge evaluator is not calibrated; calibrate it before evaluating",
        )
    config = dict(version.config)
    config.setdefault("evaluator", evaluator_name)
    config.setdefault("evaluator_version", version.version)

    baseline_run = await benchmarking.create_run(
        db, tenant_id, f"{exp.name}-baseline", dataset_name, [str(exp.baseline_model_id)], config
    )
    candidate_run = await benchmarking.create_run(
        db, tenant_id, f"{exp.name}-candidate", dataset_name, [str(exp.candidate_model_id)], config
    )
    await benchmarking.run_benchmark(db, tenant_id, baseline_run.id)
    await benchmarking.run_benchmark(db, tenant_id, candidate_run.id)

    baseline_result = (
        (
            await db.execute(
                select(benchmarking.BenchmarkResult).where(
                    benchmarking.BenchmarkResult.run_id == baseline_run.id,
                    benchmarking.BenchmarkResult.model_id == exp.baseline_model_id,
                )
            )
        )
        .scalars()
        .first()
    )
    candidate_result = (
        (
            await db.execute(
                select(benchmarking.BenchmarkResult).where(
                    benchmarking.BenchmarkResult.run_id == candidate_run.id,
                    benchmarking.BenchmarkResult.model_id == exp.candidate_model_id,
                )
            )
        )
        .scalars()
        .first()
    )
    if baseline_result is None or candidate_result is None:
        raise ValueError("benchmark produced no results for baseline or candidate")

    baseline_score = float(baseline_result.score_mean or 0.0)
    candidate_score = float(candidate_result.score_mean or 0.0)
    delta = candidate_score - baseline_score
    outcome = "inconclusive"
    status: str
    if delta < -abs(float(exp.max_regression)):
        status = "rolled_back"
        outcome = "rolled_back"
    elif delta >= float(exp.min_improvement):
        status = "completed"
        outcome = "promoted"
    else:
        status = "completed"
        outcome = "inconclusive"

    exp.status = status
    exp.evidence = {
        "baseline": {
            "score_mean": baseline_score,
            "accuracy": baseline_result.accuracy,
            "latency_ms_p50": baseline_result.latency_ms_p50,
            "cost_usd": baseline_result.cost_usd,
            "simulation": baseline_result.simulation,
            "dataset_hash": baseline_result.details.get("dataset_hash"),
        },
        "candidate": {
            "score_mean": candidate_score,
            "accuracy": candidate_result.accuracy,
            "latency_ms_p50": candidate_result.latency_ms_p50,
            "cost_usd": candidate_result.cost_usd,
            "simulation": candidate_result.simulation,
            "dataset_hash": candidate_result.details.get("dataset_hash"),
        },
        "delta": round(delta, 6),
        "max_regression": exp.max_regression,
        "min_improvement": exp.min_improvement,
        "outcome": outcome,
        "evaluator": exp.evaluator,
        "metric": exp.metric,
        "trials": exp.trials,
    }
    await db.commit()
    await db.refresh(exp)
    await add_event(
        db,
        tenant_id,
        exp,
        "evaluated",
        "experiment-evaluate",
        note=f"outcome={outcome}",
        payload={
            "baseline_score_mean": baseline_score,
            "candidate_score_mean": candidate_score,
            "delta": round(delta, 6),
            "outcome": outcome,
        },
    )
    terminal_action = {
        "promoted": "promoted",
        "rolled_back": "rolled_back",
        "inconclusive": "inconclusive",
    }[outcome]
    await add_event(
        db, tenant_id, exp, terminal_action, "experiment-evaluate", note=f"final={outcome}"
    )
    return exp


async def _evaluators_for(
    db: AsyncSession, tenant_id: uuid.UUID, name: str
) -> tuple[Any, Any]:
    from app.services import evaluators as ev_svc

    return await ev_svc.ensure_builtin_version(db, tenant_id, name, None)


async def assign(
    db: AsyncSession, tenant_id: uuid.UUID, exp: Experiment, subject_id: str
) -> dict[str, Any]:
    if exp.status != "running":
        raise HTTPException(
            status_code=409, detail="experiment must be running for canary assignment"
        )
    if exp.mode == "shadow":
        return {
            "experiment_id": str(exp.id),
            "subject_id": subject_id,
            "variant": "baseline",
            "shadow": True,
            "traffic_percent": 0,
            "status": exp.status,
        }
    if exp.traffic_percent <= 0 or exp.traffic_percent >= 100:
        return {
            "experiment_id": str(exp.id),
            "subject_id": subject_id,
            "variant": "baseline",
            "shadow": False,
            "traffic_percent": 0,
            "status": exp.status,
        }
    digest = hashlib.sha256(f"{exp.id}:{subject_id}".encode()).hexdigest()
    bucket = int(digest[:16], 16) % 100
    variant = "candidate" if bucket < exp.traffic_percent else "baseline"
    return {
        "experiment_id": str(exp.id),
        "subject_id": subject_id,
        "variant": variant,
        "shadow": False,
        "traffic_percent": exp.traffic_percent,
        "status": exp.status,
    }
