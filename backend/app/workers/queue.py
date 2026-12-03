"""Redis Streams job queue.

The API process only produces jobs; `python -m app.workers.worker` consumes them.
PostgreSQL remains the source of truth — a job carries IDs, never payloads.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import ResponseError

JOB_EVALUATE = "evaluate_run"
JOB_BENCHMARK = "benchmark_run"
JOB_KINDS = frozenset({JOB_EVALUATE, JOB_BENCHMARK})


@dataclass(frozen=True)
class Job:
    kind: str
    tenant_id: uuid.UUID
    run_id: uuid.UUID
    job_id: uuid.UUID

    def fields(self) -> dict[str, str]:
        return {
            "job_id": str(self.job_id),
            "kind": self.kind,
            "tenant_id": str(self.tenant_id),
            "run_id": str(self.run_id),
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
        )


class JobQueue:
    def __init__(
        self,
        redis: Redis,
        *,
        stream: str,
        group: str,
        consumer: str,
    ) -> None:
        self.redis = redis
        self.stream = stream
        self.group = group
        self.consumer = consumer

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
        )

    async def close(self) -> None:
        await self.redis.aclose()

    async def enqueue(self, job: Job) -> str:
        entry_id = await self.redis.xadd(self.stream, job.fields())
        return str(entry_id)

    async def ensure_group(self) -> None:
        try:
            await self.redis.xgroup_create(self.stream, self.group, id="0", mkstream=True)
        except ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    async def read(self, *, block_ms: int, count: int) -> list[tuple[str, dict[str, str]]]:
        """Read new entries, returning ``(entry_id, fields)`` pairs."""
        response = await self.redis.xreadgroup(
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
