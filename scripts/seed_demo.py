"""Fill a local instance with synthetic demo data, through the public API.

Everything is generated: 60 days of traces, one objective, one budget, and a benchmark
that is simulated when the server has no provider key. It illustrates the console and is
not a measurement of any real agent or model.

Usage: python scripts/seed_demo.py [base_url] [number_of_traces]
Set AETHER_API_KEY when the server requires a key (admin scope).
"""

import json
import os
import random
import sys
import urllib.request
import uuid
from datetime import UTC, datetime, timedelta

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/") + "/api/v1"
COUNT = int(sys.argv[2]) if len(sys.argv) > 2 else 400
KEY = {"X-API-Key": os.environ["AETHER_API_KEY"]} if "AETHER_API_KEY" in os.environ else {}

# Steps of each agent, in order. All three depend on the same database.
AGENTS = {
    "demo-support-agent": [
        ("classify_request", "llm"),
        ("query_database", "tool"),
        ("write_reply", "llm"),
    ],
    "demo-research-agent": [
        ("search_docs", "retrieval"),
        ("query_database", "tool"),
        ("summarize", "llm"),
    ],
    "demo-report-agent": [
        ("plan_report", "llm"),
        ("query_database", "tool"),
        ("draft_report", "llm"),
        ("send_report", "tool"),
    ],
}
QUESTIONS = [
    ("What is the capital of France?", "Paris"),
    ("What is the capital of Italy?", "Rome"),
    ("What is 2 + 2?", "4"),
    ("Which ocean is the largest?", "Pacific"),
]


def call(path, payload=None, method="POST", headers=None):
    request = urllib.request.Request(
        BASE + path,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Content-Type": "application/json", **KEY, **(headers or {})},
        method=method,
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def names(path, field="name"):
    return {item[field] for item in call(f"{path}?limit=100", method="GET")["items"]}


def build_trace(rng, models, now):
    # Half of the runs fall in the last two days, so the shortest window can be compared.
    draw = rng.random()
    if draw < 0.27:
        hours_ago = rng.uniform(0.1, 24)
    elif draw < 0.5:
        hours_ago = rng.uniform(24, 48)
    else:
        hours_ago = rng.uniform(48, 24 * 60)
    clock = now - timedelta(hours=hours_ago)
    agent = rng.choice(list(AGENTS))
    # The support agent gets worse during the last day, to give the overview a story.
    failure_rate = 0.24 if agent == "demo-support-agent" and hours_ago < 24 else 0.05
    failed = rng.random() < failure_rate
    question, answer = rng.choice(QUESTIONS)
    started = clock
    spans = []

    def add(name, kind, latency_ms, **fields):
        nonlocal clock
        begin, clock = clock, clock + timedelta(milliseconds=latency_ms)
        spans.append(
            {
                "name": name,
                "kind": kind,
                "status": "ok",
                "started_at": begin.isoformat(),
                "ended_at": clock.isoformat(),
                "latency_ms": round(latency_ms, 1),
                **fields,
            }
        )

    steps = AGENTS[agent]
    # Most failures come from the shared database; a few come from another tool.
    tools = [name for name, kind in steps if kind != "llm"]
    stops_at = "query_database" if rng.random() < 0.8 else rng.choice(tools)
    for name, kind in steps:
        if kind != "llm":
            if failed and name == stops_at:
                error = {"status": "error", "error": "synthetic upstream error"}
                add(name, kind, rng.lognormvariate(6, 0.6), **error)
                break
            add(name, kind, rng.lognormvariate(5, 0.6))
            continue
        model = rng.choice(models)
        tokens_in, tokens_out = rng.randint(200, 3000), rng.randint(50, 900)
        cost = (
            tokens_in * model["cost_input_per_1k"] + tokens_out * model["cost_output_per_1k"]
        ) / 1000
        add(
            name,
            kind,
            rng.lognormvariate(6.8, 0.6),
            model=model["model_id"],
            tokens_input=tokens_in,
            tokens_output=tokens_out,
            cost_usd=cost,
            input={"prompt": question},
            output={"text": answer},
        )
    return {
        "agent_name": agent,
        "status": "failed" if failed else "completed",
        "started_at": started.isoformat(),
        "ended_at": clock.isoformat(),
        "metadata": {"source": "synthetic-demo"},
        "spans": spans,
    }


def seed_governance():
    if "Demo success rate" not in names("/slos"):
        call("/slos", {"name": "Demo success rate", "objective": 0.95, "window_days": 7})
    if "Demo monthly budget" not in names("/budgets"):
        call("/budgets", {"name": "Demo monthly budget", "period": "monthly", "limit_usd": 10})


def seed_benchmark(models):
    if "demo-questions" in names("/evaluations/datasets"):
        return
    dataset = call("/evaluations/datasets", {"name": "demo-questions", "kind": "qa"})
    for question, answer in QUESTIONS:
        call(
            f"/evaluations/datasets/{dataset['id']}/items",
            {"input": {"prompt": question}, "expected": {"answer": answer}},
        )
    run = call(
        "/benchmarks/runs",
        {
            "name": "Demo benchmark",
            "dataset": "demo-questions",
            "config": {
                "model_ids": [model["id"] for model in models[:4]],
                "evaluator": "contains",
                "trials": 1,
            },
        },
    )
    # Never spend the user's provider quota from a demo script.
    if run["config"].get("provider_mode") == "simulation":
        call(f"/benchmarks/runs/{run['id']}/execute")


def main():
    rng = random.Random(42)
    now = datetime.now(UTC)
    models = call("/models", method="GET")["items"]
    traces = [build_trace(rng, models, now) for _ in range(COUNT)]
    for start in range(0, COUNT, 100):
        call(
            "/ingest/traces",
            {"traces": traces[start : start + 100]},
            headers={"Idempotency-Key": f"seed-demo-{uuid.uuid4()}"},
        )
    detected = call("/failures/detect-all")["detected"]
    seed_governance()
    seed_benchmark(models)
    print(f"{COUNT} synthetic traces created, {detected} failures detected")


if __name__ == "__main__":
    main()
