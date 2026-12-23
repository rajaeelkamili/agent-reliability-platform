from __future__ import annotations

from typing import Any

from aether_sdk.client import AetherClient


class AetherLangChainCallback:
    """Minimal LangChain callback handler recording LLM calls as AETHER spans.

    Usage:
        handler = AetherLangChainCallback(aether_client)
        llm = ChatOpenAI(callbacks=[handler])
    """

    def __init__(self, aether_client: AetherClient, *, agent_name: str = "langchain"):
        self._aether = aether_client
        self._agent = agent_name
        self._pending: dict[str, dict[str, Any]] = {}

    def on_llm_start(
        self,
        serialized: dict[str, Any],
        prompts: list[str],
        *,
        run_id: Any,
        **kwargs: Any,
    ) -> None:
        model = (serialized.get("kwargs") or {}).get("model_name")
        if model is None:
            model = (serialized.get("id") or [""])[-1]
        self._pending[str(run_id)] = {
            "model": model,
            "prompts": prompts,
            "started": None,
        }

    def on_llm_end(self, response: Any, *, run_id: Any, **kwargs: Any) -> None:
        rid = str(run_id)
        info = self._pending.pop(rid, {})
        model = info.get("model")
        text = None
        try:
            text = response.generations[0][0].text
        except (AttributeError, IndexError, TypeError):
            text = None
        usage = {}
        try:
            usage = response.llm_output.get("token_usage", {}) if response.llm_output else {}
        except (AttributeError, TypeError):
            usage = {}
        with self._aether.trace(self._agent, metadata={"provider": "langchain"}) as trace:
            with self._aether.span(
                "langchain.llm",
                kind="llm",
                model=model,
                attributes={"langchain.model": model},
            ) as span:
                span.set_input({"prompts": info.get("prompts")})
                span.set_output({"text": text})
                span.set_usage(
                    tokens_input=int(usage.get("prompt_tokens", 0)),
                    tokens_output=int(usage.get("completion_tokens", 0)),
                    cost_usd=0.0,
                )
                trace.finish()

    def on_llm_error(self, error: BaseException, *, run_id: Any, **kwargs: Any) -> None:
        rid = str(run_id)
        info = self._pending.pop(rid, {})
        with self._aether.trace(self._agent, metadata={"provider": "langchain"}) as trace:
            with self._aether.span(
                "langchain.llm",
                kind="llm",
                model=info.get("model"),
            ) as span:
                span.set_input({"prompts": info.get("prompts")})
                span.finish(error=f"{type(error).__name__}: {error}")
                trace.finish(error=f"{type(error).__name__}: {error}")
