from __future__ import annotations

import time
import uuid
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx

from aether_sdk.redaction import DEFAULT_REDACT_KEYS, redact


class AetherError(RuntimeError):
    """Raised when the AETHER API rejects a request."""

    def __init__(self, message: str, status_code: int | None = None, body: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.body = body


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


@dataclass
class SpanData:
    name: str
    kind: str = "chain"
    model: str | None = None
    parent_span_id: str | None = None
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    status: str = "ok"
    started_at: datetime = field(default_factory=_now)
    ended_at: datetime | None = None
    latency_ms: float | None = None
    input: dict[str, Any] | None = None
    output: dict[str, Any] | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    tokens_input: int = 0
    tokens_output: int = 0
    cost_usd: float = 0.0
    _started_perf: float = field(default_factory=time.perf_counter, repr=False)

    def set_input(self, value: dict[str, Any]) -> SpanData:
        self.input = value
        return self

    def set_output(self, value: dict[str, Any]) -> SpanData:
        self.output = value
        return self

    def set_usage(
        self,
        tokens_input: int = 0,
        tokens_output: int = 0,
        cost_usd: float = 0.0,
    ) -> SpanData:
        self.tokens_input = tokens_input
        self.tokens_output = tokens_output
        self.cost_usd = cost_usd
        return self

    def finish(self, status: str | None = None, error: str | None = None) -> None:
        self.ended_at = _now()
        self.latency_ms = round((time.perf_counter() - self._started_perf) * 1000, 3)
        if error is not None:
            self.error = error
            self.status = "error"
        elif status is not None:
            self.status = status

    def to_payload(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "parent_span_id": self.parent_span_id,
            "name": self.name,
            "kind": self.kind,
            "status": self.status,
            "started_at": _iso(self.started_at),
            "ended_at": _iso(self.ended_at),
            "latency_ms": self.latency_ms,
            "input": self.input,
            "output": self.output,
            "attributes": self.attributes,
            "error": self.error,
            "tokens_input": self.tokens_input,
            "tokens_output": self.tokens_output,
            "cost_usd": self.cost_usd,
            "model": self.model,
        }


@dataclass
class TraceData:
    agent_name: str
    metadata: dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    status: str = "running"
    started_at: datetime = field(default_factory=_now)
    ended_at: datetime | None = None
    spans: list[SpanData] = field(default_factory=list)
    _started_perf: float = field(default_factory=time.perf_counter, repr=False)

    def finish(self, status: str | None = None, error: str | None = None) -> None:
        self.ended_at = _now()
        if error is not None:
            self.status = "failed"
        elif status is not None:
            self.status = status
        elif self.status == "running":
            self.status = "completed"

    def to_payload(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "agent_name": self.agent_name,
            "status": self.status,
            "started_at": _iso(self.started_at),
            "ended_at": _iso(self.ended_at),
            "metadata": self.metadata,
            "spans": [span.to_payload() for span in self.spans],
        }


class _SpanContext:
    def __init__(self, client: AetherClient, span: SpanData):
        self._client = client
        self.span = span
        self._token: Token | None = None

    def __enter__(self) -> SpanData:
        self._token = self._client._current_span.set(self.span)
        return self.span

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._token is not None:
            self._client._current_span.reset(self._token)
        if exc is not None:
            self.span.finish(error=f"{exc_type.__name__}: {exc}")
        else:
            self.span.finish()


class _TraceContext:
    def __init__(self, client: AetherClient, trace: TraceData):
        self._client = client
        self.trace = trace
        self._token: Token | None = None

    def __enter__(self) -> TraceData:
        self._token = self._client._current_trace.set(self.trace)
        return self.trace

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._token is not None:
            self._client._current_trace.reset(self._token)
        if exc is not None:
            self.trace.finish(error=f"{exc_type.__name__}: {exc}")
        else:
            self.trace.finish()
        self._client._enqueue(self.trace)


class AetherClient:
    """Synchronous client for AETHER's ingestion API.

    Example:
        with AetherClient("http://localhost:8000", api_key) as client:
            with client.trace("support-agent") as trace:
                with client.span("retrieve", kind="retrieval") as span:
                    span.set_output({"documents": 3})
                with client.span("call-model", kind="llm", model="gpt-4o-mini") as span:
                    span.set_usage(tokens_input=800, tokens_output=200, cost_usd=0.0009)
    """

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
        http_client: httpx.Client | None = None,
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
        self._http = http_client or httpx.Client(timeout=10.0)
        self._buffer: list[TraceData] = []
        self._current_trace: ContextVar[TraceData | None] = ContextVar(
            f"aether_trace_{id(self)}", default=None
        )
        self._current_span: ContextVar[SpanData | None] = ContextVar(
            f"aether_span_{id(self)}", default=None
        )

    def __enter__(self) -> AetherClient:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            self.flush()
        finally:
            self.close()

    def close(self) -> None:
        if self._owns_client:
            self._http.close()

    def trace(
        self,
        agent_name: str,
        *,
        metadata: dict[str, Any] | None = None,
        status: str = "running",
    ) -> _TraceContext:
        return _TraceContext(
            self,
            TraceData(agent_name=agent_name, metadata=metadata or {}, status=status),
        )

    def span(
        self,
        name: str,
        *,
        kind: str = "chain",
        model: str | None = None,
        attributes: dict[str, Any] | None = None,
    ) -> _SpanContext:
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
        return _SpanContext(self, span)

    def _enqueue(self, trace: TraceData) -> None:
        self._buffer.append(trace)
        if len(self._buffer) >= self.batch_size:
            self.flush()

    def _payload(self, traces: list[TraceData]) -> dict[str, Any]:
        return {
            "traces": [
                redact(trace.to_payload(), self.redact_keys, self.max_field_chars)
                for trace in traces
            ]
        }

    def flush(self) -> dict[str, Any]:
        """Send buffered traces. Retries reuse the same Idempotency-Key."""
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
                response = self._http.post(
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
                time.sleep(self.retry_backoff_seconds * (2**attempt))
        raise AetherError(f"ingest failed after retries: {last_error}") from last_error
