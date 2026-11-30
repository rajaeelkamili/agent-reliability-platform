from __future__ import annotations

import hashlib
import json
import math
import random
import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import Evaluator, EvaluatorVersion
from app.services import providers


@dataclass(frozen=True, slots=True)
class EvaluatorSpec:
    name: str
    kind: str
    description: str
    config: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class EvalOutcome:
    score: float
    passed: bool
    confidence: float | None = None
    details: dict[str, Any] = field(default_factory=dict)


BUILTIN_SPECS: dict[str, EvaluatorSpec] = {
    "exact_match": EvaluatorSpec(
        name="exact_match",
        kind="deterministic",
        description="Normalized exact match between the expected answer and the output.",
        config={"threshold": 1.0},
    ),
    "contains": EvaluatorSpec(
        name="contains",
        kind="reference",
        description="The expected answer appears in the output (case-insensitive substring).",
        config={"threshold": 1.0},
    ),
    "token_f1": EvaluatorSpec(
        name="token_f1",
        kind="reference",
        description="Token-level F1 between the expected answer and the output.",
        config={"threshold": 0.5},
    ),
    "judge": EvaluatorSpec(
        name="judge",
        kind="judge",
        description="LLM judge scored against a rubric. Requires calibration before trust.",
        config={
            "scale": 5,
            "threshold": 0.6,
            "temperature": 0.0,
            "seed": 0,
            "rubric": (
                "Score the answer from 1 to 5 for correctness against the reference answer. "
                "Return only JSON of the form {\"score\": <integer>}."
            ),
        },
    ),
}


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def expected_answer(expected: dict[str, Any] | None) -> str | None:
    if not expected:
        return None
    answer = expected.get("answer")
    return None if answer is None else str(answer)


def exact_match(output: str, expected: str, _config: dict[str, Any]) -> EvalOutcome:
    score = 1.0 if _normalize(output) == _normalize(expected) else 0.0
    return EvalOutcome(score=score, passed=score >= 1.0, details={"method": "exact_match"})


def contains(output: str, expected: str, _config: dict[str, Any]) -> EvalOutcome:
    score = 1.0 if _normalize(expected) in _normalize(output) else 0.0
    return EvalOutcome(score=score, passed=score >= 1.0, details={"method": "contains"})


def token_f1(output: str, expected: str, _config: dict[str, Any]) -> EvalOutcome:
    expected_tokens = _tokens(expected)
    output_tokens = _tokens(output)
    if not expected_tokens or not output_tokens:
        return EvalOutcome(
            score=0.0,
            passed=False,
            details={"method": "token_f1", "note": "empty token set"},
        )
    remaining = list(output_tokens)
    overlap = 0
    for token in expected_tokens:
        if token in remaining:
            remaining.remove(token)
            overlap += 1
    precision = overlap / len(output_tokens)
    recall = overlap / len(expected_tokens)
    f1 = 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
    return EvalOutcome(
        score=round(f1, 6),
        passed=False,
        details={
            "method": "token_f1",
            "precision": round(precision, 6),
            "recall": round(recall, 6),
            "overlap": overlap,
        },
    )


async def judge(
    output: str,
    expected: str,
    config: dict[str, Any],
    model_id: str,
) -> EvalOutcome:
    rubric = config.get("rubric", BUILTIN_SPECS["judge"].config["rubric"])
    scale = max(2, int(config.get("scale", 5)))
    prompt = (
        f"{rubric}\n\nReference answer: {expected}\nCandidate answer: {output}\n"
        f"Return JSON only."
    )
    completion = await providers.complete(
        model_id,
        prompt,
        temperature=float(config.get("temperature", 0.0)),
        seed=int(config.get("seed", 0)),
    )
    match = re.search(r"\d+(?:\.\d+)?", completion.text)
    if match is None:
        raise ValueError("judge response did not contain a numeric score")
    raw = float(match.group(0))
    clamped = max(1.0, min(float(scale), raw))
    score = (clamped - 1.0) / (scale - 1.0)
    return EvalOutcome(
        score=round(score, 6),
        passed=score >= float(config.get("threshold", 0.6)),
        confidence=None,
        details={
            "method": "judge",
            "raw_score": raw,
            "scale": scale,
            "model": completion.model,
            "simulation": completion.simulation,
            "response": completion.text[:500],
        },
    )


async def evaluate(
    name: str,
    output: str,
    expected: str,
    config: dict[str, Any],
    model_id: str,
) -> EvalOutcome:
    if name == "exact_match":
        return exact_match(output, expected, config)
    if name == "contains":
        return contains(output, expected, config)
    if name == "token_f1":
        return token_f1(output, expected, config)
    if name == "judge":
        return await judge(output, expected, config, model_id)
    raise ValueError(f"unknown evaluator: {name}")


def code_hash(name: str, version: int, config: dict[str, Any]) -> str:
    payload = json.dumps(
        {"name": name, "version": version, "config": config}, sort_keys=True
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


async def ensure_builtin_version(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    name: str,
    version: int | None = None,
) -> tuple[Evaluator, EvaluatorVersion]:
    spec = BUILTIN_SPECS.get(name)
    if spec is None:
        raise ValueError(f"unknown evaluator: {name}")
    wanted = version or 1

    evaluator = (
        await db.execute(
            select(Evaluator).where(
                Evaluator.tenant_id == tenant_id, Evaluator.name == spec.name
            )
        )
    ).scalar_one_or_none()
    if evaluator is None:
        evaluator = Evaluator(
            tenant_id=tenant_id,
            name=spec.name,
            kind=spec.kind,
            description=spec.description,
        )
        db.add(evaluator)
        await db.flush()

    record = (
        await db.execute(
            select(EvaluatorVersion).where(
                EvaluatorVersion.tenant_id == tenant_id,
                EvaluatorVersion.evaluator_id == evaluator.id,
                EvaluatorVersion.version == wanted,
            )
        )
    ).scalar_one_or_none()
    if record is None:
        record = EvaluatorVersion(
            tenant_id=tenant_id,
            evaluator_id=evaluator.id,
            version=wanted,
            config=spec.config,
            code_hash=code_hash(spec.name, wanted, spec.config),
            calibration={},
        )
        db.add(record)
        await db.flush()
    return evaluator, record


def bootstrap_mean_ci(
    scores: list[float],
    seed: int,
    resamples: int = 1000,
    alpha: float = 0.05,
) -> tuple[float, float]:
    if not scores:
        return 0.0, 0.0
    if len(scores) == 1:
        return scores[0], scores[0]
    rng = random.Random(seed)
    means = []
    for _ in range(resamples):
        sample = [scores[rng.randrange(len(scores))] for _ in scores]
        means.append(sum(sample) / len(sample))
    means.sort()
    low_index = max(0, math.ceil((alpha / 2) * len(means)) - 1)
    high_index = max(0, math.ceil((1 - alpha / 2) * len(means)) - 1)
    return round(means[low_index], 6), round(means[min(high_index, len(means) - 1)], 6)
