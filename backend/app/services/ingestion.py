from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import ensure_utc
from app.models.entities import IngestBatch
from app.models.trace import AgentTrace, Span
from app.schemas.ingest import (
    IngestBatchRequest,
    IngestBatchResponse,
    IngestSpan,
    IngestTrace,
    IngestTraceResult,
)


class IdempotencyConflict(Exception):
    pass


class IngestConflict(Exception):
    pass


def _request_hash(payload: IngestBatchRequest) -> str:
    return hashlib.sha256(payload.model_dump_json().encode("utf-8")).hexdigest()


def _span_defaults(payload: IngestSpan, tenant_id: uuid.UUID, trace_id: uuid.UUID) -> dict:
    now = datetime.now(UTC)
    started_at = ensure_utc(payload.started_at) or now
    ended_at = ensure_utc(payload.ended_at)
    latency = payload.latency_ms
    if latency is None and ended_at is not None:
        latency = (ended_at - started_at).total_seconds() * 1000
    return {
        "id": payload.id or uuid.uuid4(),
        "tenant_id": tenant_id,
        "trace_id": trace_id,
        "otel_span_id": payload.otel_span_id,
        "parent_span_id": payload.parent_span_id,
        "name": payload.name,
        "kind": payload.kind or "chain",
        "status": payload.status or "ok",
        "started_at": started_at,
        "ended_at": ended_at,
        "latency_ms": latency,
        "input": payload.input,
        "output": payload.output,
        "attributes": payload.attributes or {},
        "error": payload.error,
        "tokens_input": payload.tokens_input or 0,
        "tokens_output": payload.tokens_output or 0,
        "cost_usd": payload.cost_usd or 0.0,
        "model": payload.model,
    }


async def _upsert_trace(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID | None,
    payload: IngestTrace,
) -> tuple[AgentTrace, bool, int, int]:
    trace_id = payload.id or uuid.uuid4()
    trace = await db.get(AgentTrace, trace_id)
    if trace is not None and trace.tenant_id != tenant_id:
        raise IngestConflict("trace id already belongs to another tenant")
    created = trace is None
    terminal = payload.status in {"completed", "failed", "cancelled"}
    started_at = ensure_utc(payload.started_at)
    ended_at = ensure_utc(payload.ended_at)
    if trace is None:
        trace = AgentTrace(
            id=trace_id,
            tenant_id=tenant_id,
            project_id=project_id,
            otel_trace_id=payload.otel_trace_id,
            agent_name=payload.agent_name or "unknown",
            status=payload.status or "running",
            started_at=started_at or datetime.now(UTC),
            ended_at=ended_at,
            is_complete=terminal and payload.ended_at is not None,
            metadata_=payload.metadata or {},
        )
        db.add(trace)
        await db.flush()
    else:
        if payload.otel_trace_id:
            trace.otel_trace_id = payload.otel_trace_id
        if payload.agent_name and payload.agent_name != "unknown":
            trace.agent_name = payload.agent_name
        if payload.status and not (trace.status == "failed" and payload.status != "failed"):
            trace.status = payload.status
        if started_at is not None:
            trace.started_at = min(trace.started_at, started_at)
        if ended_at is not None:
            trace.ended_at = ended_at
        if payload.metadata:
            trace.metadata_ = {**(trace.metadata_ or {}), **payload.metadata}
        if terminal and trace.ended_at is not None:
            trace.is_complete = True

    spans_created = 0
    spans_updated = 0
    for span_payload in payload.spans:
        span_id = span_payload.id or uuid.uuid4()
        span = await db.get(Span, span_id)
        if span is not None and span.tenant_id != tenant_id:
            raise IngestConflict("span id already belongs to another tenant")
        if span is None:
            db.add(Span(**_span_defaults(span_payload, tenant_id, trace.id)))
            spans_created += 1
        else:
            if span.trace_id != trace.id:
                raise IngestConflict("span id already belongs to another trace")
            if span_payload.otel_span_id:
                span.otel_span_id = span_payload.otel_span_id
            if span_payload.parent_span_id is not None:
                span.parent_span_id = span_payload.parent_span_id
            if span_payload.kind:
                span.kind = span_payload.kind
            if span_payload.status:
                span.status = span_payload.status
            if span_payload.started_at is not None:
                span.started_at = ensure_utc(span_payload.started_at) or span.started_at
            if span_payload.ended_at is not None:
                span.ended_at = ensure_utc(span_payload.ended_at)
            if span_payload.latency_ms is not None:
                span.latency_ms = span_payload.latency_ms
            if span_payload.input is not None:
                span.input = span_payload.input
            if span_payload.output is not None:
                span.output = span_payload.output
            if span_payload.attributes:
                span.attributes = {**(span.attributes or {}), **span_payload.attributes}
            if span_payload.error is not None:
                span.error = span_payload.error
            if span_payload.tokens_input is not None:
                span.tokens_input = span_payload.tokens_input
            if span_payload.tokens_output is not None:
                span.tokens_output = span_payload.tokens_output
            if span_payload.cost_usd is not None:
                span.cost_usd = span_payload.cost_usd
            if span_payload.model is not None:
                span.model = span_payload.model
            spans_updated += 1
        await db.flush()

    totals = (
        await db.execute(
            select(
                func.coalesce(func.sum(Span.tokens_input + Span.tokens_output), 0),
                func.coalesce(func.sum(Span.cost_usd), 0.0),
            ).where(Span.trace_id == trace.id, Span.tenant_id == tenant_id)
        )
    ).one()
    trace.total_tokens = int(totals[0] or 0)
    trace.total_cost_usd = float(totals[1] or 0.0)

    return trace, created, spans_created, spans_updated


def _batch_response(batch: IngestBatch, *, replay: bool) -> IngestBatchResponse:
    if batch.status == "completed" and batch.result:
        return IngestBatchResponse(**{**batch.result, "replay": replay})
    return IngestBatchResponse(
        batch_id=str(batch.id),
        status=batch.status,
        replay=replay,
        traces=[],
        spans_accepted=0,
        spans_updated=0,
        error=batch.error,
    )


async def _find_batch(
    db: AsyncSession, tenant_id: uuid.UUID, idempotency_key: str
) -> IngestBatch | None:
    return (
        await db.execute(
            select(IngestBatch).where(
                IngestBatch.tenant_id == tenant_id,
                IngestBatch.idempotency_key == idempotency_key,
            )
        )
    ).scalar_one_or_none()


async def _replay_or_conflict(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    idempotency_key: str,
    request_hash: str,
    *,
    queued: bool,
) -> IngestBatchResponse | None:
    """Return a replay for an existing key, or raise on an incompatible one."""
    existing = await _find_batch(db, tenant_id, idempotency_key)
    if existing is None:
        return None
    if existing.request_hash != request_hash:
        raise IdempotencyConflict("Idempotency-Key was already used with a different payload")
    if existing.status == "failed":
        raise IdempotencyConflict(
            "The previous attempt with this Idempotency-Key failed; retry with a new key"
        )
    if not queued and existing.status != "completed":
        raise IdempotencyConflict("A request with this Idempotency-Key is still being processed")
    return _batch_response(existing, replay=True)


async def submit_batch(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID | None,
    idempotency_key: str,
    payload: IngestBatchRequest,
    *,
    queued: bool,
) -> tuple[IngestBatchResponse, bool]:
    """Create a batch and either process it now or leave it for the worker.

    For queued batches the validated payload is persisted on the row, so the
    Redis message carries only the batch id. The caller enqueues after this
    returns; `discard_batch` compensates if the queue is unavailable.
    """
    request_hash = _request_hash(payload)
    replay = await _replay_or_conflict(
        db, tenant_id, idempotency_key, request_hash, queued=queued
    )
    if replay is not None:
        return replay, True

    batch = IngestBatch(
        tenant_id=tenant_id,
        project_id=project_id,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        status="queued" if queued else "processing",
        result={},
        request_payload=payload.model_dump(mode="json") if queued else None,
    )
    db.add(batch)
    try:
        await db.flush()
    except IntegrityError:
        # A concurrent request with the same key won the insert race.
        await db.rollback()
        replay = await _replay_or_conflict(
            db, tenant_id, idempotency_key, request_hash, queued=queued
        )
        if replay is None:
            raise
        return replay, True

    if not queued:
        return await process_batch(db, tenant_id, batch.id, payload), False

    await db.commit()
    return _batch_response(batch, replay=False), False


async def process_batch(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    batch_id: uuid.UUID,
    payload: IngestBatchRequest | None = None,
) -> IngestBatchResponse:
    """Apply one batch. Safe to call again for the same batch id."""
    batch = (
        await db.execute(
            select(IngestBatch)
            .where(IngestBatch.id == batch_id, IngestBatch.tenant_id == tenant_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if batch is None:
        raise LookupError(f"ingest batch {batch_id} not found")
    if batch.status == "completed" and batch.result:
        return IngestBatchResponse(**{**batch.result, "replay": True})

    if payload is None:
        if not batch.request_payload:
            raise ValueError("ingest batch has no stored payload")
        payload = IngestBatchRequest.model_validate(batch.request_payload)

    batch.attempts = (batch.attempts or 0) + 1
    try:
        results: list[IngestTraceResult] = []
        total_created = 0
        total_updated = 0
        for trace_payload in payload.traces:
            trace, created, spans_created, spans_updated = await _upsert_trace(
                db, tenant_id, batch.project_id, trace_payload
            )
            total_created += spans_created
            total_updated += spans_updated
            results.append(
                IngestTraceResult(
                    trace_id=str(trace.id),
                    status="created" if created else "updated",
                    spans_created=spans_created,
                    spans_updated=spans_updated,
                )
            )
        response = IngestBatchResponse(
            batch_id=str(batch.id),
            status="completed",
            replay=False,
            traces=results,
            spans_accepted=total_created,
            spans_updated=total_updated,
        )
        batch.status = "completed"
        batch.result = response.model_dump(mode="json")
        batch.request_payload = None
        batch.error = None
        await db.commit()
    except Exception as exc:
        await db.rollback()
        await _record_failure(db, tenant_id, batch_id, exc)
        raise

    return response


async def _record_failure(
    db: AsyncSession, tenant_id: uuid.UUID, batch_id: uuid.UUID, exc: Exception
) -> None:
    """Best-effort failure record; the original exception is re-raised by callers."""
    try:
        batch = (
            await db.execute(
                select(IngestBatch).where(
                    IngestBatch.id == batch_id, IngestBatch.tenant_id == tenant_id
                )
            )
        ).scalar_one_or_none()
        if batch is None:
            return
        batch.status = "failed"
        batch.error = str(exc)[:500]
        await db.commit()
    except Exception:  # pragma: no cover - the connection itself is broken
        await db.rollback()


async def discard_batch(db: AsyncSession, tenant_id: uuid.UUID, batch_id: uuid.UUID) -> None:
    """Remove a queued batch whose job could not be published."""
    await db.execute(
        delete(IngestBatch).where(
            IngestBatch.id == batch_id, IngestBatch.tenant_id == tenant_id
        )
    )
    await db.commit()


async def get_batch(
    db: AsyncSession, tenant_id: uuid.UUID, batch_id: uuid.UUID
) -> IngestBatchResponse | None:
    batch = (
        await db.execute(
            select(IngestBatch).where(
                IngestBatch.id == batch_id, IngestBatch.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()
    if batch is None:
        return None
    return _batch_response(batch, replay=False)


async def ingest_batch(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID | None,
    idempotency_key: str,
    payload: IngestBatchRequest,
) -> tuple[IngestBatchResponse, bool]:
    """Synchronous ingestion, used by OTLP and when async ingestion is off."""
    return await submit_batch(
        db, tenant_id, project_id, idempotency_key, payload, queued=False
    )

