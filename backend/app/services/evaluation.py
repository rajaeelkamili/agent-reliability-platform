from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any

from openai import AsyncOpenAI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.entities import EvalRun, EvalDataset, EvalItem, LLMModel
from app.services.models import get_model, estimate_cost


async def run_eval(db: AsyncSession, run_id: uuid.UUID) -> EvalRun:
    run = await db.get(EvalRun, run_id)
    if not run:
        raise ValueError("run not found")
    run.status = "running"
    await db.commit()

    ds = await db.get(EvalDataset, run.dataset_id)
    items: list[EvalItem] = []
    if ds:
        r = await db.execute(select(EvalItem).where(EvalItem.dataset_id == ds.id))
        items = list(r.scalars().all())

    model = await get_model(db, run.model_id) if run.model_id else None
    model_id_str = model.model_id if model else settings.default_llm_model

    client = AsyncOpenAI(api_key=settings.openai_api_key, base_url=settings.openai_base_url)

    correct = 0
    latencies = []
    total_tokens = 0
    total_cost = 0.0
    samples = 0
    for item in items:
        prompt = str(item.input.get("prompt") or item.input.get("question") or item.input)
        expected = item.expected.get("answer") if item.expected else None
        t0 = time.perf_counter()
        try:
            resp = await client.chat.completions.create(
                model=model_id_str,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
            )
            out = resp.choices[0].message.content or ""
            usage = resp.usage
            ti = usage.prompt_tokens if usage else 0
            to = usage.completion_tokens if usage else 0
            total_tokens += ti + to
            if model:
                total_cost += estimate_cost(model, ti, to)
            lat = (time.perf_counter() - t0) * 1000
            latencies.append(lat)
            samples += 1
            if expected is None or str(expected).lower() in out.lower():
                correct += 1
        except Exception:
            samples += 1
            continue

    acc = correct / samples if samples else 0.0
    avg_lat = sum(latencies) / len(latencies) if latencies else 0.0
    run.metrics = {
        "accuracy": round(acc, 4),
        "avg_latency_ms": round(avg_lat, 2),
        "samples": samples,
        "correct": correct,
        "total_tokens": total_tokens,
        "total_cost_usd": round(total_cost, 4),
    }
    run.status = "completed"
    run.completed_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(run)
    return run


async def create_run(db: AsyncSession, dataset_id: uuid.UUID, model_id: uuid.UUID | None, config: dict[str, Any] | None = None) -> EvalRun:
    run = EvalRun(dataset_id=dataset_id, model_id=model_id, status="pending", config=config or {})
    db.add(run)
    await db.commit()
    await db.refresh(run)
    return run
