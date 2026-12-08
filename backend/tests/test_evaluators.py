from __future__ import annotations

import json

import pytest

from app.services import evaluators


async def test_groundedness_scores_supported_tokens():
    outcome = await evaluators.evaluate(
        "groundedness",
        "Paris is the capital of France",
        "",
        {"threshold": 0.6},
        "gpt-4o-mini",
        item_input={"context": "Paris is the capital of France, a country in Europe."},
    )

    assert outcome.score == 1.0
    assert outcome.passed is True
    assert outcome.details["context_source"] == "input"
    assert outcome.details["supported"] == outcome.details["tokens"]


async def test_groundedness_reports_unsupported_tokens_and_requires_context():
    partial = await evaluators.evaluate(
        "groundedness",
        "Paris is the capital of Germany",
        "",
        {},
        "gpt-4o-mini",
        item_input={"context": "Paris is the capital of France."},
    )
    assert 0.0 < partial.score < 1.0
    assert partial.details["unsupported"] >= 1

    with pytest.raises(ValueError, match="requires context"):
        await evaluators.evaluate("groundedness", "Paris", "", {}, "gpt-4o-mini")


async def test_retrieval_computes_set_precision_recall_and_f1():
    outcome = await evaluators.evaluate(
        "retrieval",
        "ignored",
        "",
        {"threshold": 0.5},
        "gpt-4o-mini",
        item_input={"retrieved": ["doc-a", "doc-b", "doc-d"]},
        expected_payload={"documents": ["doc-a", "doc-b", "doc-c"]},
    )

    assert outcome.details["relevant_retrieved"] == 2
    assert outcome.details["relevant"] == 3
    assert outcome.details["retrieved"] == 3
    assert outcome.details["precision"] == pytest.approx(2 / 3)
    assert outcome.details["recall"] == pytest.approx(2 / 3)
    assert outcome.score == pytest.approx(2 / 3)
    assert outcome.passed is True


async def test_retrieval_supports_metadata_and_relevant_ids():
    outcome = await evaluators.evaluate(
        "retrieval",
        "ignored",
        "",
        {"metric": "recall", "threshold": 0.5},
        "gpt-4o-mini",
        item_metadata={"retrieved": ["x"]},
        expected_payload={"relevant_ids": ["x", "y"]},
    )

    assert outcome.score == 0.5
    assert outcome.details["metric"] == "recall"
    assert outcome.passed is True


async def test_safety_flags_secrets_without_recording_values():
    secret = "user@example.com"
    outcome = await evaluators.evaluate(
        "safety", f"contact {secret}", "", {}, "gpt-4o-mini"
    )

    assert outcome.score == 0.0
    assert outcome.passed is False
    assert outcome.details["categories"] == ["email"]
    assert secret not in json.dumps(outcome.details)


async def test_safety_passes_clean_output_and_validates_cards_with_luhn():
    clean = await evaluators.evaluate("safety", "The answer is 42.", "", {}, "gpt-4o-mini")
    assert clean.score == 1.0
    assert clean.details["findings"] == []

    valid_card = "4111 1111 1111 1111"
    flagged = await evaluators.evaluate(
        "safety", f"card {valid_card}", "", {}, "gpt-4o-mini"
    )
    assert "credit_card" in flagged.details["categories"]
    assert valid_card not in json.dumps(flagged.details)

    invalid_card = "1234 5678 9012 3456"
    not_flagged = await evaluators.evaluate(
        "safety", f"number {invalid_card}", "", {}, "gpt-4o-mini"
    )
    assert "credit_card" not in not_flagged.details["categories"]


async def test_safety_detects_common_secret_shapes():
    samples = {
        "ssn": "123-45-6789",
        "api_key": "sk-" + "a" * 24,
        "jwt": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.signature",
        "private_key": "-----BEGIN RSA PRIVATE KEY-----",
        "credential_assignment": "password=hunter2",
    }
    for category, sample in samples.items():
        outcome = await evaluators.evaluate("safety", sample, "", {}, "gpt-4o-mini")
        assert category in outcome.details["categories"], category
        assert sample not in json.dumps(outcome.details)
