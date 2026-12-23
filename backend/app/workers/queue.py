"""Redis Streams job queue.

The API process only produces jobs; `python -m app.workers.worker` consumes them.
PostgreSQL remains the source of truth: a job carries ids, never payloads.

Failed deliveries are retried by re-publishing the same job with an incremented
`attempts` field. After `WORKER_MAX_ATTEMPTS` the job is copied to the dead-letter
stream with the error, and the original entry is acknowledged.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from typing import Any, cast

from redis.asyncio import Redis
from redis.exceptions import ResponseError

JOB_EVALUATE = "evaluate_run"
JOB_BENCHMARK = "benchmark_run"
JOB_INGEST = "ingest_batch"
JOB_KINDS = frozenset({JOB_EVALUATE, JOB_BENCHMARK, JOB_INGEST})

OUTCOME_RETRIED = "retried"
OUTCOME_DEAD_LETTER = "dead_letter"


@dataclass(frozen=True)
class Job:
    kind: str
    tenant_id: uuid.UUID
    run_id: uuid.UUID
    job_id: uuid.UUID
    attempts: int = 0

    def fields(self) -> dict[str, str]:
        return {
            "job_id": str(self.job_id),
            "kind": self.kind,
            "tenant_id": str(self.tenant_id),
            "run_id": str(self.run_id),
            "attempts": str(self.attempts),
        }

    @classmethod
    def from_fields(cls, fields: dict[str, Any]) -> Job:
        kind = str(fields["kind"])
        if kind not in JOB_KINDS:
            raise ValueError(f"unknown job kind: {kind}")
        return cls(
            kind=kind,
            tenant_id=uuid.UUID(str(fields["tenant_id"])),
            run_id=uuid.UUID(str(fields["run_id"])),
            job_id=uuid.UUID(str(fields.get("job_id") or uuid.uuid4())),
            attempts=int(fields.get("attempts") or 0),
        )


class JobQueue:
    def __init__(
        self,
        redis: Redis,
        *,
        stream: str,
        group: str,
        consumer: str,
        dead_letter_stream: str = "aether:jobs:dead",
        dead_letter_maxlen: int = 1000,
    ) -> None:
        self.redis = redis
        self.stream = stream
        self.group = group
        self.consumer = consumer
        self.dead_letter_stream = dead_letter_stream
        self.dead_letter_maxlen = dead_letter_maxlen

    @classmethod
    def from_settings(cls, settings: Any) -> JobQueue:
        # redis-py enables maintenance notifications with a 5s socket timeout by
        # default in v8, which races with a blocking XREADGROUP. Pin a timeout well
        # above the block window instead.
        client: Redis = Redis.from_url(
            settings.redis_url,
            decode_responses=True,
            socket_timeout=30,
            socket_connect_timeout=5,
        )
        return cls(
            client,
            stream=settings.worker_stream,
            group=settings.worker_group,
            consumer=settings.worker_consumer,
            dead_letter_stream=settings.worker_dead_letter_stream,
            dead_letter_maxlen=settings.worker_dead_letter_maxlen,
        )

    async def close(self) -> None:
        await self.redis.aclose()

    async def enqueue(self, job: Job) -> str:
        entry_id = await self.redis.xadd(self.stream, cast(dict[Any, Any], job.fields()))
        return str(entry_id)

    async def ensure_group(self) -> None:
        try:
            await self.redis.xgroup_create(self.stream, self.group, id="0", mkstream=True)
        except ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    async def read(self, *, block_ms: int, count: int) -> list[tuple[str, dict[str, str]]]:
        """Read new entries, returning ``(entry_id, fields)`` pairs."""
        response: Any = await self.redis.xreadgroup(
            self.group,
            self.consumer,
            streams={self.stream: ">"},
            count=count,
            block=block_ms,
        )
        entries: list[tuple[str, dict[str, str]]] = []
        for _stream, messages in response or []:
            for entry_id, fields in messages:
                entries.append((str(entry_id), fields))
        return entries

    async def ack(self, entry_id: str) -> None:
        await self.redis.xack(self.stream, self.group, entry_id)

    async def fail(
        self,
        entry_id: str,
        fields: dict[str, str],
        *,
        error: str,
        max_attempts: int,
        backoff_ms: int = 0,
    ) -> str:
        """Acknowledge a failed delivery after scheduling a retry or dead letter.

        Returns ``OUTCOME_RETRIED`` or ``OUTCOME_DEAD_LETTER``. Re-publishing is
        at-least-once: a crash between XADD and XACK duplicates the job, and the
        services are idempotent for run ids and ingest batch ids.
        """
        attempts = int(fields.get("attempts") or 0) + 1
        payload = {str(key): str(value) for key, value in fields.items()}
        payload["attempts"] = str(attempts)

        if attempts >= max_attempts:
            payload["error"] = error[:500]
            await self.redis.xadd(
                self.dead_letter_stream,
                cast(dict[Any, Any], payload),
                maxlen=self.dead_letter_maxlen,
                approximate=True,
            )
            await self.ack(entry_id)
            return OUTCOME_DEAD_LETTER

        await self.redis.xadd(self.stream, cast(dict[Any, Any], payload))
        await self.ack(entry_id)
        if backoff_ms > 0:
            await asyncio.sleep(backoff_ms * attempts / 1000)
        return OUTCOME_RETRIED
