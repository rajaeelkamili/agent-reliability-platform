from __future__ import annotations

import asyncio
from typing import Any

from aether_sdk.client import AetherClient


def _usage(response: Any) -> tuple[int, int]:
    usage = getattr(response, "usage", None)
    if usage is None:
        return 0, 0
    prompt = getattr(usage, "prompt_tokens", None)
    completion = getattr(usage, "completion_tokens", None)
    if prompt is None:
        prompt = getattr(usage, "input_tokens", 0)
    if completion is None:
        completion = getattr(usage, "output_tokens", 0)
    return int(prompt or 0), int(completion or 0)


def _content(response: Any) -> Any:
    try:
        choice = response.choices[0]
        message = getattr(choice, "message", None)
        if message is not None:
            return getattr(message, "content", None)
    except (AttributeError, IndexError, TypeError):
        pass
    return None


def instrument_openai(
    aether_client: AetherClient,
    openai_client: Any,
    *,
    agent_name: str = "openai",
) -> Any:
    """Wrap an OpenAI (v1) client so chat completions are recorded as AETHER spans.

    Returns the patched client. Requires the `openai` package only at call time; the
    wrapper is duck-typed and works with fakes in tests.
    """
    completions = openai_client.chat.completions
    original = completions.create

    def _record(kwargs: dict[str, Any], response: Any, *, error: Exception | None = None) -> None:
        model = kwargs.get("model")
        messages = kwargs.get("messages")
        prompt_tokens, completion_tokens = _usage(response) if response is not None else (0, 0)
        with aether_client.trace(agent_name, metadata={"provider": "openai"}) as trace:
            with aether_client.span(
                "openai.chat.completions",
                kind="llm",
                model=model,
                attributes={"openai.model": model},
            ) as span:
                span.set_input({"messages": messages})
                if response is not None:
                    span.set_output({"content": _content(response)})
                    span.set_usage(
                        tokens_input=prompt_tokens,
                        tokens_output=completion_tokens,
                        cost_usd=0.0,
                    )
                if error is not None:
                    span.finish(error=f"{type(error).__name__}: {error}")
                    trace.finish(error=f"{type(error).__name__}: {error}")
                else:
                    trace.finish()

    if asyncio.iscoroutinefunction(original):

        async def async_wrapped(*args: Any, **kwargs: Any) -> Any:
            if kwargs.get("stream"):
                return await original(*args, **kwargs)
            try:
                response = await original(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001
                _record(kwargs, None, error=exc)
                raise
            _record(kwargs, response)
            return response

        completions.create = async_wrapped
    else:

        def sync_wrapped(*args: Any, **kwargs: Any) -> Any:
            if kwargs.get("stream"):
                return original(*args, **kwargs)
            try:
                response = original(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001
                _record(kwargs, None, error=exc)
                raise
            _record(kwargs, response)
            return response

        completions.create = sync_wrapped

    return openai_client
