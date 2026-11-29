from __future__ import annotations

import time
import uuid
from typing import Any

from openai import AsyncOpenAI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.entities import BenchmarkRun, BenchmarkResult, EvalDataset, EvalItem, LLMModel
from app.services.models import get_model, estimate_cost


async def _call_model(model: LLMModel, prompt: str) -> tuple[str, int, int, float]:
    client = AsyncOpenAI(api_key=settings.openai_api_key, base_url=settings.openai_base_url)
    t0 = time.perf_counter()
    resp = await client.chat.completions.create(
        model=model.model_id,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.0,
    )
    latency = (time.perf_counter() - t0) * 1000
    choice = resp.choices[0].message.content or ""
    usage = resp.usage
    ti = usage.prompt_tokens if usage else 0
    to = usage.completion_tokens if usage else 0
    return choice, ti, to, latency


async def run_benchmark(db: AsyncSession, run_id: uuid.UUID) -> BenchmarkRun:
    run = await db.get(BenchmarkRun, run_id)
    if not run:
        raise ValueError("run not found")
    run.status = "running"
    await db.commit()

    # dataset items
    ds = await db.execute(select(EvalDataset).where(EvalDataset.name == run.dataset))
    dataset = ds.scalar_one_or_none()
    items: list[EvalItem] = []
    if dataset:
        r = await db.execute(select(EvalItem).where(EvalItem.dataset_id == dataset.id))
        items = list(r.scalars().all())

    model_ids = run.config.get("model_ids", [])
    models = []
    for mid in model_ids:
        m = await get_model(db, uuid.UUID(mid))
        if m:
            models.append(m)

    for m in models:
        correct = 0
        latencies = []
        tokens_total = 0
        cost_total = 0.0
        samples = 0
        for item in items:
            prompt = str(item.input.get("prompt") or item.input.get("question") or item.input)
            expected = item.expected.get("answer") if item.expected else None
            try:
                out, ti, to, lat = await _call_model(m, prompt)
                tokens_total += ti + to
                cost_total += estimate_cost(m, ti, to)
                latencies.append(lat)
                samples += 1
                if expected is None or str(expected).lower() in out.lower():
                    correct += 1
            except Exception:
                samples += 1
                continue
        acc = (correct / samples) if samples else 0.0
        lat_sorted = sorted(latencies)
        p50 = lat_sorted[len(lat_sorted) // 2] if lat_sorted else 0.0
        p95 = lat_sorted[int(len(lat_sorted) * 0.95)] if lat_sorted else 0.0
        res = BenchmarkResult(
            run_id=run.id,
            model_id=m.id,
            accuracy=round(acc, 4),
            latency_ms_p50=round(p50, 2),
            latency_ms_p95=round(p95, 2),
            tokens_total=tokens_total,
            cost_usd=round(cost_total, 4),
            samples=samples,
            details={"correct": correct},
        )
        db.add(res)

    run.status = "completed"
    run.completed_at = __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
    await db.commit()
    await db.refresh(run)
    return run


async def create_run(db: AsyncSession, name: str, dataset: str, model_ids: list[str], config: dict[str, Any] | None = None) -> BenchmarkRun:
    run = BenchmarkRun(name=name, dataset=dataset, status="pending", config={"model_ids": model_ids, **(config or {})})
    db.add(run)
    await db.commit()
    await db.refresh(run)
    return run
