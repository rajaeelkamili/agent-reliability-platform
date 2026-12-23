# Python SDK

The SDK in `sdk/python` emits agent traces to AETHER's idempotent batch ingestion API. It is
synchronous, dependency-light (only `httpx`), and intentionally small: it does not wrap a model
provider or auto-instrument a framework.

## Install

```bash
pip install -e ./sdk/python
```

## Quick start

```python
from aether_sdk import AetherClient

with AetherClient("http://localhost:8000", api_key="...") as client:
    with client.trace("support-agent", metadata={"env": "production"}):
        with client.span("retrieve", kind="retrieval") as span:
            span.set_input({"query": "refund policy"})
            span.set_output({"documents": 2})
        with client.span("call-model", kind="llm", model="gpt-4o-mini") as span:
            span.set_usage(tokens_input=120, tokens_output=40, cost_usd=0.0004)
            span.set_output({"text": "Refunds are available within 30 days."})
```

Leaving the `trace()` context finishes the trace (`completed`), or marks it `failed` if an
exception escapes. Leaving a `span()` context sets its latency from `time.perf_counter` and marks it
`error` with the exception text if one escapes. Nested spans automatically reference their parent
span by id.

`AetherClient` also works as a context manager. On exit it flushes buffered traces and closes the
HTTP client.

## API

| Member | Description |
|---|---|
| `AetherClient(base_url, api_key=None, *, batch_size=50, max_retries=2, retry_backoff_seconds=0.25, redact_keys=None, max_field_chars=20_000, http_client=None)` | Create a client |
| `client.trace(agent_name, *, metadata=None, status="running")` | Context manager for a trace |
| `client.span(name, *, kind="chain", model=None, attributes=None)` | Context manager for a span; requires an active trace |
| `span.set_input(dict)` / `span.set_output(dict)` | Attach payloads |
| `span.set_usage(tokens_input=, tokens_output=, cost_usd=)` | Attach usage |
| `client.flush()` | Send buffered traces; returns the API response |
| `client.close()` | Close the owned HTTP client |

## Batching and retries

- Traces are buffered and sent when the buffer reaches `batch_size`, or on `flush()`.
- Every flush uses one `Idempotency-Key`; retries reuse the same key, so the server replays rather
  than duplicates the batch.
- Network errors and `5xx` responses are retried with exponential backoff up to `max_retries`.
- `4xx` responses raise `AetherError` immediately and are not retried. The failed batch stays
  buffered so the caller can inspect or retry deliberately.

## Redaction

`aether_sdk.redaction.redact` recursively replaces values under sensitive keys (`api_key`,
`authorization`, `password`, `secret`, and similar) with `[REDACTED]`, and truncates strings longer
than `max_field_chars`. Prompt and completion content is **not** redacted by default because the
platform is designed to store it; add `prompt` or `output` to `redact_keys` if your deployment must
avoid storing content.

## Example

A runnable end-to-end example is in [`examples/sdk_quickstart.py`](../examples/sdk_quickstart.py).

## OpenTelemetry exporter

For applications already instrumented with OpenTelemetry, install the optional dependency and attach
the exporter to a tracer provider:

```bash
pip install "aether-sdk[otel]"
```

```python
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from aether_sdk.otel import AetherSpanExporter

exporter = AetherSpanExporter("http://localhost:8000", api_key="...")
provider = TracerProvider(resource=Resource.create({"service.name": "checkout-agent"}))
provider.add_span_processor(BatchSpanProcessor(exporter))
```

The exporter posts OTLP/HTTP JSON to `/api/v1/otlp/v1/traces`. It maps `gen_ai.*`, `llm.*`,
`traceloop.span.kind`, and `openinference.span.kind` attributes to AETHER spans, tokens, cost,
model, and input/output payloads, and reports partial failures through OTLP's
`partialSuccess.rejectedSpans`.

## Limitations

- Synchronous only; there is no asyncio client.
- Trace ingestion only; evaluation, benchmark, and governance APIs are HTTP-only.
- No automatic OpenAI/LangChain instrumentation yet.
- Spans are buffered with their trace; very long traces are sent at trace close or when the batch
  fills.
