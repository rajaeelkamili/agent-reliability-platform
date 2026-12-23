from __future__ import annotations

import json

import httpx

from aether_sdk import AetherClient
from aether_sdk.integrations.langchain import AetherLangChainCallback


class _Gen:
    def __init__(self, text):
        self.text = text


class _Response:
    def __init__(self, text, prompt_tokens=5, completion_tokens=3):
        self.generations = [[_Gen(text)]]
        self.llm_output = {
            "token_usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
            }
        }


def test_langchain_callback_records_span():
    captured: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content))
        return httpx.Response(202, json={"ok": True})

    http = httpx.Client(transport=httpx.MockTransport(handler))
    aether = AetherClient("http://aether.local", "key", http_client=http)
    handler_cb = AetherLangChainCallback(aether)

    handler_cb.on_llm_start({"kwargs": {"model_name": "gpt-4o-mini"}}, ["hello"], run_id="r1")
    handler_cb.on_llm_end(_Response("world"), run_id="r1")
    aether.flush()

    trace = captured[0]["traces"][0]
    span = trace["spans"][0]
    assert span["model"] == "gpt-4o-mini"
    assert span["tokens_input"] == 5
    assert span["tokens_output"] == 3
    assert span["output"]["text"] == "world"
    aether.close()
