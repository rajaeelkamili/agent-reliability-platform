from __future__ import annotations

import json

import httpx

from aether_sdk import AetherClient
from aether_sdk.integrations.openai import instrument_openai


class _Usage:
    def __init__(self, prompt_tokens, completion_tokens):
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens


class _Message:
    def __init__(self, content):
        self.content = content


class _Choice:
    def __init__(self, content):
        self.message = _Message(content)


class _Response:
    def __init__(self, content, prompt_tokens=12, completion_tokens=8):
        self.choices = [_Choice(content)]
        self.usage = _Usage(prompt_tokens, completion_tokens)


class _Completions:
    def __init__(self):
        self.calls = 0

    def create(self, **kwargs):
        self.calls += 1
        if kwargs.get("model") == "boom":
            raise RuntimeError("provider down")
        return _Response("hello world", 12, 8)


class _Chat:
    def __init__(self):
        self.completions = _Completions()


class _OpenAIClient:
    def __init__(self):
        self.chat = _Chat()


def test_instrument_openai_records_span():
    captured: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content))
        return httpx.Response(202, json={"ok": True})

    http = httpx.Client(transport=httpx.MockTransport(handler))
    aether = AetherClient("http://aether.local", "key", http_client=http)
    client = _OpenAIClient()
    instrument_openai(aether, client)

    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": "hi"}],
    )
    assert response.choices[0].message.content == "hello world"
    aether.flush()

    assert len(captured) == 1
    trace = captured[0]["traces"][0]
    assert trace["status"] == "completed"
    span = trace["spans"][0]
    assert span["kind"] == "llm"
    assert span["model"] == "gpt-4o-mini"
    assert span["tokens_input"] == 12
    assert span["tokens_output"] == 8
    assert span["input"]["messages"][0]["content"] == "hi"
    assert span["output"]["content"] == "hello world"
    aether.close()


def test_instrument_openai_records_error():
    captured: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content))
        return httpx.Response(202, json={"ok": True})

    http = httpx.Client(transport=httpx.MockTransport(handler))
    aether = AetherClient("http://aether.local", "key", http_client=http)
    client = _OpenAIClient()
    instrument_openai(aether, client)

    try:
        client.chat.completions.create(model="boom", messages=[])
    except RuntimeError:
        pass
    aether.flush()

    trace = captured[0]["traces"][0]
    assert trace["status"] == "failed"
    assert trace["spans"][0]["status"] == "error"
    aether.close()
