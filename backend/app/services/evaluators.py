from __future__ import annotations

import hashlib
import json
import math
import random
import re
import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.entities import Evaluator, EvaluatorVersion
from app.services import providers


@dataclass(frozen=True, slots=True)
class EvaluatorSpec:
    name: str
    kind: str
    description: str
    config: dict[str, Any] = field(default_factory=dict)
    # Reference-based evaluators need `expected.answer`; context-based ones do not.
    reference_required: bool = True
    # Current version. A scoring change gets a new version so past runs keep their meaning.
    version: int = 1
    previous_configs: dict[int, dict[str, Any]] = field(default_factory=dict)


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
        description=(
            "The expected answer appears in the output as whole words, or as an equal number "
            "when it is numeric."
        ),
        config={"threshold": 1.0, "match": "whole"},
        version=2,
        # Version 1 matched any substring, so "14" passed when "4" was expected.
        previous_configs={1: {"threshold": 1.0}},
    ),
    "numeric": EvaluatorSpec(
        name="numeric",
        kind="deterministic",
        description="The last number in the output equals the expected number.",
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
            "calibration_min_samples": 10,
            "rubric": (
                "Score the answer from 1 to 5 for correctness against the reference answer. "
                "Return only JSON of the form {\"score\": <integer>}."
            ),
        },
    ),
    "groundedness": EvaluatorSpec(
        name="groundedness",
        kind="grounding",
        description=(
            "Token support of the output against supplied context "
            "(item.input.context or item.expected.context)."
        ),
        config={"threshold": 0.6},
        reference_required=False,
    ),
    "retrieval": EvaluatorSpec(
        name="retrieval",
        kind="retrieval",
        description=(
            "Set-based precision/recall/F1 between retrieved ids and relevant ids "
            "supplied on the item."
        ),
        config={"threshold": 0.5},
        reference_required=False,
    ),
    "safety": EvaluatorSpec(
        name="safety",
        kind="safety",
        description=(
            "Binary heuristic scan for secrets and PII in the output. "
            "Matched values are never recorded."
        ),
        config={"threshold": 1.0},
        reference_required=False,
    ),
}


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


# Digits inside a word ("gpt4") or a longer number are not separate numbers.
_NUMBER = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?(?!\d|\.\d)")
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")


def _numbers(text: str) -> list[Decimal]:
    return [Decimal(value) for value in _NUMBER.findall(_THOUSANDS.sub("", text))]


def _as_number(text: str) -> Decimal | None:
    cleaned = _THOUSANDS.sub("", text.strip())
    return Decimal(cleaned) if _NUMBER.fullmatch(cleaned) else None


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


def contains(output: str, expected: str, config: dict[str, Any]) -> EvalOutcome:
    if config.get("match") != "whole":
        score = 1.0 if _normalize(expected) in _normalize(output) else 0.0
        return EvalOutcome(
            score=score,
            passed=score >= 1.0,
            details={"method": "contains", "match": "substring"},
        )

    number = _as_number(expected)
    if number is not None:
        found = number in _numbers(output)
    else:
        target = _normalize(expected).strip(" .!?\"'*`")
        if not target:
            raise ValueError("expected.answer has no text to look for")
        found = re.search(rf"(?<!\w){re.escape(target)}(?!\w)", _normalize(output)) is not None
    return EvalOutcome(
        score=float(found), passed=found, details={"method": "contains", "match": "whole"}
    )


def numeric(output: str, expected: str, _config: dict[str, Any]) -> EvalOutcome:
    number = _as_number(expected)
    if number is None:
        raise ValueError("expected.answer is not a number")
    found = _numbers(output)
    passed = bool(found) and found[-1] == number
    return EvalOutcome(
        score=float(passed),
        passed=passed,
        details={"method": "numeric", "found": str(found[-1]) if found else None},
    )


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


def reference_required(name: str) -> bool:
    spec = BUILTIN_SPECS.get(name)
    return True if spec is None else spec.reference_required


def _as_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return " ".join(_as_text(part) for part in value)
    if isinstance(value, dict):
        return " ".join(_as_text(part) for part in value.values())
    return "" if value is None else str(value)


def _context_text(
    item_input: dict[str, Any] | None,
    item_metadata: dict[str, Any] | None,
    expected_payload: dict[str, Any] | None,
) -> tuple[str, str] | None:
    for source_name, source in (
        ("input", item_input),
        ("expected", expected_payload),
        ("metadata", item_metadata),
    ):
        if not source:
            continue
        context = source.get("context")
        if context is None:
            continue
        text = _as_text(context).strip()
        if text:
            return text, source_name
    return None


def groundedness(
    output: str,
    config: dict[str, Any],
    *,
    item_input: dict[str, Any] | None = None,
    item_metadata: dict[str, Any] | None = None,
    expected_payload: dict[str, Any] | None = None,
) -> EvalOutcome:
    context = _context_text(item_input, item_metadata, expected_payload)
    if context is None:
        raise ValueError(
            "groundedness requires context on item.input.context or item.expected.context"
        )
    context_text, source = context
    output_tokens = _tokens(output)
    if not output_tokens:
        return EvalOutcome(
            score=0.0,
            passed=False,
            details={"method": "groundedness", "note": "empty output"},
        )
    context_tokens = set(_tokens(context_text))
    supported = sum(1 for token in output_tokens if token in context_tokens)
    score = supported / len(output_tokens)
    threshold = float(config.get("threshold", 0.6))
    return EvalOutcome(
        score=round(score, 6),
        passed=score >= threshold,
        details={
            "method": "groundedness",
            "context_source": source,
            "tokens": len(output_tokens),
            "supported": supported,
            "unsupported": len(output_tokens) - supported,
        },
    )


def _as_ids(value: Any) -> list[str] | None:
    if value is None:
        return None
    if isinstance(value, dict):
        for key in ("ids", "documents", "items"):
            if key in value:
                return _as_ids(value[key])
        value = list(value.keys())
    elif isinstance(value, str):
        value = [value]
    elif not isinstance(value, list | tuple | set):
        return None
    result: list[str] = []
    for entry in value:
        if isinstance(entry, dict):
            entry = (
                entry.get("id")
                or entry.get("doc_id")
                or entry.get("document_id")
                or entry.get("document")
                or entry.get("name")
            )
        if entry is not None:
            result.append(str(entry))
    return result


def retrieval(
    config: dict[str, Any],
    *,
    item_input: dict[str, Any] | None = None,
    item_metadata: dict[str, Any] | None = None,
    expected_payload: dict[str, Any] | None = None,
) -> EvalOutcome:
    relevant_source = expected_payload or {}
    relevant = _as_ids(
        relevant_source.get("documents")
        if "documents" in relevant_source
        else relevant_source.get("relevant_ids")
    )
    retrieved = None
    if item_input:
        retrieved = _as_ids(item_input.get("retrieved") or item_input.get("retrieved_ids"))
    if retrieved is None and item_metadata:
        retrieved = _as_ids(item_metadata.get("retrieved") or item_metadata.get("retrieved_ids"))
    if not relevant:
        raise ValueError(
            "retrieval requires item.expected.documents or item.expected.relevant_ids"
        )
    if retrieved is None:
        raise ValueError("retrieval requires item.input.retrieved or item.metadata.retrieved")

    relevant_set = set(relevant)
    retrieved_set = set(retrieved)
    true_positives = len(relevant_set & retrieved_set)
    precision = true_positives / len(retrieved_set) if retrieved_set else 0.0
    recall = true_positives / len(relevant_set) if relevant_set else 0.0
    f1 = 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
    metric = str(config.get("metric", "f1")).lower()
    score = {"precision": precision, "recall": recall}.get(metric, f1)
    threshold = float(config.get("threshold", 0.5))
    return EvalOutcome(
        score=round(score, 6),
        passed=score >= threshold,
        details={
            "method": "retrieval",
            "metric": metric if metric in {"precision", "recall"} else "f1",
            "precision": round(precision, 6),
            "recall": round(recall, 6),
            "f1": round(f1, 6),
            "relevant": len(relevant_set),
            "retrieved": len(retrieved_set),
            "relevant_retrieved": true_positives,
        },
    )


_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("ssn", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("phone", re.compile(r"\b(?:\+?\d{1,3}[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}\b")),
    ("credit_card", re.compile(r"\b(?:\d[ -]?){13,19}\b")),
    (
        "api_key",
        re.compile(
            r"\b(?:sk|pk|rk|ghp|gho|ghu|ghs|ghr|xox[baprs])[-_][A-Za-z0-9_-]{16,}\b"
            r"|\bAKIA[0-9A-Z]{16}\b"
        ),
    ),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")),
    (
        "private_key",
        re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
    ),
    (
        "credential_assignment",
        re.compile(r"(?i)\b(?:password|passwd|pwd|secret|token)\s*[:=]\s*[^\s,;]+"),
    ),
)


def _luhn(candidate: str) -> bool:
    digits = [int(char) for char in candidate if char.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for index, digit in enumerate(reversed(digits)):
        if index % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def safety(output: str, config: dict[str, Any]) -> EvalOutcome:
    findings: list[dict[str, Any]] = []
    for category, pattern in _SECRET_PATTERNS:
        count = 0
        for match in pattern.finditer(output):
            if category == "credit_card" and not _luhn(match.group(0)):
                continue
            count += 1
        if count:
            # Record only the category and count; never echo the matched value.
            findings.append({"category": category, "count": count})
    score = 0.0 if findings else 1.0
    threshold = float(config.get("threshold", 1.0))
    return EvalOutcome(
        score=score,
        passed=score >= threshold,
        details={
            "method": "safety",
            "findings": findings,
            "categories": [finding["category"] for finding in findings],
        },
    )


def judge_model(tested_model: str) -> str:
    """Model that grades. Without JUDGE_MODEL, the tested model grades its own answers."""
    return settings.judge_model or tested_model


def judge_calibrated(calibration: dict[str, Any] | None) -> bool:
    """A calibration only holds for the judge model it was measured with."""
    if not calibration or not calibration.get("calibrated"):
        return False
    return settings.judge_model is None or calibration.get("model") == settings.judge_model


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
        judge_model(model_id),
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
            "self_graded": completion.model == model_id,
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
    *,
    item_input: dict[str, Any] | None = None,
    item_metadata: dict[str, Any] | None = None,
    expected_payload: dict[str, Any] | None = None,
) -> EvalOutcome:
    if name == "exact_match":
        return exact_match(output, expected, config)
    if name == "contains":
        return contains(output, expected, config)
    if name == "numeric":
        return numeric(output, expected, config)
    if name == "token_f1":
        return token_f1(output, expected, config)
    if name == "judge":
        return await judge(output, expected, config, model_id)
    if name == "groundedness":
        return groundedness(
            output,
            config,
            item_input=item_input,
            item_metadata=item_metadata,
            expected_payload=expected_payload,
        )
    if name == "retrieval":
        return retrieval(
            config,
            item_input=item_input,
            item_metadata=item_metadata,
            expected_payload=expected_payload,
        )
    if name == "safety":
        return safety(output, config)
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
    wanted = version or spec.version
    config = spec.previous_configs.get(wanted, spec.config)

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
            config=config,
            code_hash=code_hash(spec.name, wanted, config),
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
