from __future__ import annotations

import asyncio
import uuid
from contextvars import ContextVar, Token
from typing import Any

import httpx

from aether_sdk.client import AetherError, SpanData, TraceData
from aether_sdk.redaction import DEFAULT_REDACT_KEYS, redact


class _AsyncSpanContext:
    def __init__(self, client: AsyncAetherClient, span: SpanData):
        self._client = client
        self.span = span
        self._token: Token | None = None

    async def __aenter__(self) -> SpanData:
        self._token = self._client._current_span.set(self.span)
        return self.span

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._token is not None:
            self._client._current_span.reset(self._token)
        if exc is not None:
            self.span.finish(error=f"{exc_type.__name__}: {exc}")
        else:
            self.span.finish()


class _AsyncTraceContext:
    def __init__(self, client: AsyncAetherClient, trace: TraceData):
        self._client = client
        self.trace = trace
        self._token: Token | None = None

    async def __aenter__(self) -> TraceData:
        self._token = self._client._current_trace.set(self.trace)
        return self.trace

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._token is not None:
            self._client._current_trace.reset(self._token)
        if exc is not None:
            self.trace.finish(error=f"{exc_type.__name__}: {exc}")
        else:
            self.trace.finish()
        await self._client._enqueue(self.trace)


class AsyncAetherClient:
    """Asynchronous client for AETHER's ingestion API."""

    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        *,
        batch_size: int = 50,
        max_retries: int = 2,
        retry_backoff_seconds: float = 0.25,
        redact_keys: set[str] | None = None,
        max_field_chars: int = 20_000,
        http_client: httpx.AsyncClient | None = None,
    ):
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.batch_size = batch_size
        self.max_retries = max_retries
        self.retry_backoff_seconds = retry_backoff_seconds
        self.redact_keys = redact_keys or set(DEFAULT_REDACT_KEYS)
        self.max_field_chars = max_field_chars
        self._owns_client = http_client is None
        self._http = http_client or httpx.AsyncClient(timeout=10.0)
        self._buffer: list[TraceData] = []
        self._current_trace: ContextVar[TraceData | None] = ContextVar(
            f"aether_async_trace_{id(self)}", default=None
        )
        self._current_span: ContextVar[SpanData | None] = ContextVar(
            f"aether_async_span_{id(self)}", default=None
        )

    async def __aenter__(self) -> AsyncAetherClient:
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        try:
            await self.flush()
        finally:
            await self.close()

    async def close(self) -> None:
        if self._owns_client:
            await self._http.aclose()

    def trace(
        self,
        agent_name: str,
        *,
        metadata: dict[str, Any] | None = None,
        status: str = "running",
    ) -> _AsyncTraceContext:
        return _AsyncTraceContext(
            self, TraceData(agent_name=agent_name, metadata=metadata or {}, status=status)
        )

    def span(
        self,
        name: str,
        *,
        kind: str = "chain",
        model: str | None = None,
        attributes: dict[str, Any] | None = None,
    ) -> _AsyncSpanContext:
        trace = self._current_trace.get()
        if trace is None:
            raise RuntimeError("span() requires an active trace() context")
        parent = self._current_span.get()
        span = SpanData(
            name=name,
            kind=kind,
            model=model,
            parent_span_id=parent.id if parent is not None else None,
            attributes=attributes or {},
        )
        trace.spans.append(span)
        return _AsyncSpanContext(self, span)

    async def _enqueue(self, trace: TraceData) -> None:
        self._buffer.append(trace)
        if len(self._buffer) >= self.batch_size:
            await self.flush()

    def _payload(self, traces: list[TraceData]) -> dict[str, Any]:
        return {
            "traces": [
                redact(trace.to_payload(), self.redact_keys, self.max_field_chars)
                for trace in traces
            ]
        }

    async def flush(self) -> dict[str, Any]:
        if not self._buffer:
            return {}
        traces = list(self._buffer)
        payload = self._payload(traces)
        key = str(uuid.uuid4())
        headers = {"Content-Type": "application/json", "Idempotency-Key": key}
        if self.api_key:
            headers["X-API-Key"] = self.api_key

        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = await self._http.post(
                    f"{self.base_url}/api/v1/ingest/traces",
                    json=payload,
                    headers=headers,
                )
            except httpx.HTTPError as exc:
                last_error = exc
            else:
                if response.status_code in {200, 201, 202}:
                    self._buffer = self._buffer[len(traces) :]
                    try:
                        return response.json()
                    except ValueError:
                        return {"status": "accepted"}
                if 400 <= response.status_code < 500:
                    detail = response.text
                    try:
                        problem = response.json()
                        detail = problem.get("detail") or problem.get("title") or detail
                    except ValueError:
                        pass
                    raise AetherError(detail, response.status_code, response.text)
                last_error = AetherError(
                    f"ingest failed with status {response.status_code}",
                    response.status_code,
                    response.text,
                )
            if attempt < self.max_retries:
                await asyncio.sleep(self.retry_backoff_seconds * (2**attempt))
        raise AetherError(f"ingest failed after retries: {last_error}") from last_error
