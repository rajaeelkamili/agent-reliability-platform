from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass

from openai import AsyncOpenAI

from app.config import settings


@dataclass(frozen=True, slots=True)
class Completion:
    text: str
    tokens_input: int
    tokens_output: int
    latency_ms: float
    provider: str
    model: str
    simulation: bool


_DETERMINISTIC_ANSWERS = {
    "2+2": "4",
    "2 + 2": "4",
    "capital of france": "Paris",
    "capital of japan": "Tokyo",
    "capital of germany": "Berlin",
}


def _mock_completion(model_id: str, prompt: str) -> Completion:
    normalized = prompt.strip().lower().rstrip("?. ")
    answer = None
    for question, response in _DETERMINISTIC_ANSWERS.items():
        if question in normalized:
            answer = response
            break
    text = answer or f"[simulation:{model_id}] deterministic response for: {prompt[:120]}"
    digest = hashlib.sha256(f"{model_id}:{prompt}".encode()).digest()
    latency_ms = 80.0 + (digest[0] / 255.0) * 220.0
    return Completion(
        text=text,
        tokens_input=max(1, len(prompt.split()) * 2),
        tokens_output=max(1, len(text.split()) * 2),
        latency_ms=round(latency_ms, 2),
        provider="mock",
        model=model_id,
        simulation=True,
    )


async def complete(
    model_id: str,
    prompt: str,
    temperature: float = 0.0,
    seed: int | None = None,
) -> Completion:
    """Call an OpenAI-compatible provider, or a deterministic mock when no key is configured."""
    if not settings.openai_api_key:
        return _mock_completion(model_id, prompt)

    client = AsyncOpenAI(
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url or None,
        max_retries=settings.llm_max_retries,
    )
    started = time.perf_counter()
    request: dict = {
        "model": model_id,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": temperature,
    }
    if seed is not None:
        request["seed"] = seed
    response = await client.chat.completions.create(**request)
    latency_ms = (time.perf_counter() - started) * 1000
    text = response.choices[0].message.content or ""
    usage = response.usage
    tokens_input = usage.prompt_tokens if usage else 0
    tokens_output = usage.completion_tokens if usage else 0
    return Completion(
        text=text,
        tokens_input=tokens_input,
        tokens_output=tokens_output,
        latency_ms=round(latency_ms, 2),
        provider="openai-compatible",
        model=model_id,
        simulation=False,
    )
