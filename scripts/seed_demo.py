"""Fill a local instance with synthetic demo traces, through the public API.

The data is generated (fixed seed). It only illustrates the dashboard and is not
a measurement of any real agent or model.

Usage: python scripts/seed_demo.py [base_url] [number_of_traces]
"""

import json
import random
import sys
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/") + "/api/v1"
COUNT = int(sys.argv[2]) if len(sys.argv) > 2 else 60

AGENTS = ["demo-support-agent", "demo-research-agent", "demo-report-agent"]
TOOLS = ["search_docs", "query_database", "send_report"]


def call(path, payload=None, method="POST"):
    request = urllib.request.Request(
        BASE + path,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Content-Type": "application/json"},
        method=method,
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def main():
    rng = random.Random(42)
    models = call("/models", method="GET")["items"]
    for _ in range(COUNT):
        trace = call(
            "/traces",
            {"agent_name": rng.choice(AGENTS), "status": "running", "metadata": {"source": "synthetic-demo"}},
        )
        failed = rng.random() < 0.12
        for step in range(rng.randint(1, 3)):
            model = rng.choice(models)
            tokens_in, tokens_out = rng.randint(200, 3000), rng.randint(50, 900)
            cost = (
                tokens_in * model["cost_input_per_1k"] + tokens_out * model["cost_output_per_1k"]
            ) / 1000
            call(
                "/traces/spans",
                {
                    "trace_id": trace["id"],
                    "name": f"llm_step_{step + 1}",
                    "kind": "llm",
                    "model": model["model_id"],
                    "tokens_input": tokens_in,
                    "tokens_output": tokens_out,
                    "cost_usd": cost,
                    "latency_ms": round(rng.lognormvariate(6.8, 0.7), 1),
                },
            )
        call(
            "/traces/spans",
            {
                "trace_id": trace["id"],
                "name": rng.choice(TOOLS),
                "kind": "tool",
                "status": "error" if failed else "ok",
                "error": "synthetic upstream error" if failed else None,
                "latency_ms": round(rng.lognormvariate(5, 0.6), 1),
            },
        )
        if failed:
            call(f"/traces/{trace['id']}", {"status": "failed"}, method="PATCH")
        call(f"/traces/{trace['id']}/finalize")
    detected = call("/failures/detect-all")["detected"]
    print(f"{COUNT} synthetic traces created, {detected} failures detected")


if __name__ == "__main__":
    main()
