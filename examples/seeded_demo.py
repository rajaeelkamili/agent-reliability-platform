"""Seeded demo scenario for AETHER.

Run against a live backend:

    export AETHER_BASE_URL=http://localhost:8000
    export AETHER_API_KEY=<admin key>
    python examples/seeded_demo.py

The script exercises every major subsystem so the console has data to display:
trace ingestion, evaluations, benchmarking, experiments, SLOs, budgets, and routing.
"""

from __future__ import annotations

import os
import uuid

import httpx

from aether_sdk import AetherClient

BASE = os.environ.get("AETHER_BASE_URL", "http://localhost:8000").rstrip("/")
KEY = os.environ.get("AETHER_API_KEY", "test-admin-key")
HEADERS = {"X-API-Key": KEY, "Content-Type": "application/json"}


def api(method: str, path: str, body: dict | None = None) -> dict:
    with httpx.Client(base_url=BASE, timeout=30.0, headers=HEADERS) as http:
        response = http.request(method, f"/api/v1{path}", json=body)
        response.raise_for_status()
        return response.json() if response.content else {}


def seed_trace() -> str:
    with AetherClient(BASE, KEY) as client:
        with client.trace("demo-agent", metadata={"scenario": "seeded-demo"}):
            with client.span("retrieve", kind="retrieval") as span:
                span.set_input({"query": "refund policy"})
                span.set_output({"documents": 2})
            with client.span("call-model", kind="llm", model="gpt-4o-mini") as span:
                span.set_usage(tokens_input=800, tokens_output=220, cost_usd=0.0009)
                span.set_output({"text": "Refunds are available within 30 days."})
    listing = api("GET", "/traces?limit=1")
    return listing["items"][0]["id"]


def seed_evaluation() -> None:
    dataset = api("POST", "/evaluations/datasets", {"name": "demo-qa", "description": "seeded"})
    dataset_id = dataset["id"]
    api("POST", f"/evaluations/datasets/{dataset_id}/items", {"input": {"q": "refund window"}, "expected": "30 days"})
    api("POST", f"/evaluations/datasets/{dataset_id}/items", {"input": {"q": "shipping"}, "expected": "3-5 days"})
    evaluator = api("POST", "/evaluations/evaluators", {"name": "contains", "kind": "contains"})
    evaluator_id = evaluator["id"]
    version = api("POST", f"/evaluations/evaluators/{evaluator_id}/versions", {"version": "v1", "config": {}})
    run = api("POST", "/evaluations/runs", {
        "dataset_id": dataset_id,
        "evaluator_id": evaluator_id,
        "evaluator_version_id": version["id"],
        "model_id": None,
        "seed": 42,
        "temperature": 0.0,
    })
    api("POST", f"/evaluations/runs/{run['id']}/execute")


def seed_benchmark() -> None:
    dataset = api("POST", "/evaluations/datasets", {"name": "demo-bench", "description": "seeded"})
    dataset_id = dataset["id"]
    api("POST", f"/evaluations/datasets/{dataset_id}/items", {"input": {"q": "x"}, "expected": "x"})
    models = api("GET", "/models")
    model_ids = [m["id"] for m in models.get("items", models if isinstance(models, list) else [])][:2]
    if not model_ids and isinstance(models, dict):
        model_ids = [m["id"] for m in models.get("items", [])][:2]
    run = api("POST", "/benchmarks/runs", {
        "name": "demo-benchmark",
        "dataset_id": dataset_id,
        "config": {"model_ids": model_ids, "evaluator": "exact_match", "seed": 7, "trials": 2},
    })
    api("POST", f"/benchmarks/runs/{run['id']}/execute")


def seed_experiment() -> None:
    models = api("GET", "/models")
    model_list = models.get("items", models if isinstance(models, list) else [])
    if len(model_list) < 2:
        return
    baseline_id = model_list[0]["id"]
    candidate_id = model_list[1]["id"]
    datasets = api("GET", "/evaluations/datasets")
    dataset_list = datasets.get("items", datasets if isinstance(datasets, list) else [])
    if not dataset_list:
        return
    dataset_id = dataset_list[0]["id"]
    experiment = api("POST", "/experiments", {
        "name": "demo-experiment",
        "baseline_model_id": baseline_id,
        "candidate_model_id": candidate_id,
        "dataset_id": dataset_id,
        "traffic_percent": 25,
        "max_regression": 0.05,
        "min_improvement": 0.01,
    })
    eid = experiment["id"]
    api("POST", f"/experiments/{eid}/submit")
    api("POST", f"/experiments/{eid}/approve", {"note": "seeded approval"})
    api("POST", f"/experiments/{eid}/start")
    api("POST", f"/experiments/{eid}/evaluate")
    api("GET", f"/experiments/{eid}/assignment?subject_id=demo-user")


def seed_governance() -> None:
    api("POST", "/slos", {
        "name": "demo-latency",
        "agent_name": "demo-agent",
        "metric": "latency_ms_p95",
        "target": 2000.0,
        "window_days": 7,
    })
    api("POST", "/budgets", {
        "name": "demo-budget",
        "scope": "agent",
        "agent_name": "demo-agent",
        "period": "monthly",
        "limit_usd": 10.0,
        "alert_threshold": 0.8,
        "hard_stop": True,
    })
    api("POST", "/routing/decide", {
        "task": "answer",
        "agent_name": "demo-agent",
        "constraints": {"max_latency_ms": 5000, "min_quality": 0.5},
    })


def main() -> None:
    print("seeding trace...")
    trace_id = seed_trace()
    print("trace:", trace_id)
    print("seeding evaluation...")
    seed_evaluation()
    print("seeding benchmark...")
    seed_benchmark()
    print("seeding experiment...")
    seed_experiment()
    print("seeding governance...")
    seed_governance()
    print("done")


if __name__ == "__main__":
    main()
