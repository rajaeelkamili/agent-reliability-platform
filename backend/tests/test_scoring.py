from __future__ import annotations

import pytest
from sqlalchemy import select

from app.config import Settings, settings
from app.services import evaluators, providers
from app.services import models as model_svc

WHOLE = evaluators.BUILTIN_SPECS["contains"].config
GROQ_URL = "https://api.groq.com/openai/v1"


@pytest.mark.parametrize(
    ("output", "expected", "passed"),
    [
        ("It is Paris.", "paris", True),
        ("The capital is **Paris**", "Paris.", True),
        ("Paris", "art", False),
        ("2 + 2 = 4.", "4", True),
        ("The answer is 14", "4", False),
        ("The answer is 4.5", "4", False),
        ("The answer is -4", "4", False),
        ("About 5km", "5", True),
        ("Total: 1,000", "1000", True),
        ("Total: 4.0", "4", True),
        ("I use gpt4", "4", False),
        ("Use C++ here", "c++", True),
    ],
)
def test_contains_matches_whole_words_and_numbers(output, expected, passed):
    assert evaluators.contains(output, expected, WHOLE).passed is passed


def test_contains_rejects_an_empty_reference():
    with pytest.raises(ValueError, match="no text"):
        evaluators.contains("anything", " . ", WHOLE)


def test_contains_version_one_keeps_its_original_behaviour():
    legacy = evaluators.BUILTIN_SPECS["contains"].previous_configs[1]

    outcome = evaluators.contains("The answer is 14", "4", legacy)

    assert outcome.passed is True
    assert outcome.details["match"] == "substring"


@pytest.mark.parametrize(
    ("output", "expected", "passed"),
    [
        ("First 3, then 4", "4", True),
        ("First 4, then 3", "4", False),
        ("10-4 = 6", "6", True),
        ("The total is 1,234.50", "1234.5", True),
        ("No number here", "4", False),
    ],
)
def test_numeric_compares_the_last_number(output, expected, passed):
    assert evaluators.numeric(output, expected, {}).passed is passed


def test_numeric_needs_a_numeric_reference():
    with pytest.raises(ValueError, match="not a number"):
        evaluators.numeric("4", "four", {})


async def _bootstrap_tenant_id(session):
    from app.models.tenancy import Tenant

    return (await session.execute(select(Tenant.id).where(Tenant.slug == "default"))).scalar_one()


async def test_contains_defaults_to_version_two_and_version_one_stays_available():
    from app.db.session import SessionLocal

    async with SessionLocal() as session:
        tenant_id = await _bootstrap_tenant_id(session)
        _, old = await evaluators.ensure_builtin_version(session, tenant_id, "contains", 1)
        _, current = await evaluators.ensure_builtin_version(session, tenant_id, "contains")

    assert (old.version, old.config) == (1, {"threshold": 1.0})
    assert (current.version, current.config["match"]) == (2, "whole")
    assert old.code_hash != current.code_hash


def _record_judge_calls(monkeypatch) -> list[str]:
    called: list[str] = []

    async def complete(model_id, prompt, temperature=0.0, seed=None):
        called.append(model_id)
        return providers.Completion('{"score": 5}', 1, 1, 1.0, "test", model_id, False)

    monkeypatch.setattr(providers, "complete", complete)
    return called


async def test_judge_model_grades_instead_of_the_tested_model(monkeypatch):
    called = _record_judge_calls(monkeypatch)

    monkeypatch.setattr(settings, "judge_model", None)
    own = await evaluators.judge("a", "a", {}, "tested")
    monkeypatch.setattr(settings, "judge_model", "grader")
    separate = await evaluators.judge("a", "a", {}, "tested")

    assert called == ["tested", "grader"]
    assert own.details["self_graded"] is True
    assert separate.details["self_graded"] is False


def test_calibration_only_holds_for_its_judge_model(monkeypatch):
    calibration = {"calibrated": True, "model": "grader"}

    monkeypatch.setattr(settings, "judge_model", "grader")
    assert evaluators.judge_calibrated(calibration)
    monkeypatch.setattr(settings, "judge_model", "other")
    assert not evaluators.judge_calibrated(calibration)
    assert not evaluators.judge_calibrated({})


def test_blank_judge_model_counts_as_unset():
    assert Settings(judge_model="").judge_model is None


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (GROQ_URL, True),
        (None, False),
        ("https://api.openai.com/v1", False),
        ("https://notgroq.com/v1", False),
    ],
)
def test_groq_is_detected_from_the_host(monkeypatch, url, expected):
    monkeypatch.setattr(settings, "openai_base_url", url)
    assert model_svc.uses_groq() is expected


def test_groq_swaps_the_built_in_models_and_keeps_custom_ones(client, monkeypatch):
    custom = {"name": "Mine", "provider": "local", "model_id": "mine"}
    assert client.post("/api/v1/models", json=custom).status_code < 300

    def active() -> set[str]:
        return {model["model_id"] for model in client.get("/api/v1/models").json()["items"]}

    before = active()
    monkeypatch.setattr(settings, "openai_base_url", GROQ_URL)
    assert active() == {"mine", "openai/gpt-oss-120b", "openai/gpt-oss-20b"}

    monkeypatch.setattr(settings, "openai_base_url", None)
    assert active() == before


def test_eval_run_no_longer_accepts_a_number_inside_another_number(client, monkeypatch):
    async def complete(model_id, prompt, temperature=0.0, seed=None):
        return providers.Completion("The answer is 14", 1, 1, 1.0, "test", model_id, False)

    monkeypatch.setattr(providers, "complete", complete)
    dataset = client.post("/api/v1/evaluations/datasets", json={"name": "maths"}).json()["id"]
    item = {"input": {"prompt": "2 + 2"}, "expected": {"answer": "4"}}
    response = client.post(f"/api/v1/evaluations/datasets/{dataset}/items", json=item)
    assert response.status_code < 300, response.text

    accuracy = {}
    for version in (1, 2):
        run = client.post(
            "/api/v1/evaluations/runs",
            json={"dataset_id": dataset, "evaluator": "contains", "evaluator_version": version},
        ).json()
        body = client.post(f"/api/v1/evaluations/runs/{run['id']}/execute").json()
        accuracy[version] = body["metrics"]["accuracy"]

    assert accuracy == {1: 1.0, 2: 0.0}
