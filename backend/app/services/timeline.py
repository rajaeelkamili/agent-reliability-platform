from __future__ import annotations

from collections import defaultdict

from app.models.trace import AgentTrace, Span
from app.schemas.timeline import CriticalPathStep, TimelineSpan, TraceTimeline


def _duration_ms(span: Span) -> float:
    if span.latency_ms is not None:
        return max(0.0, float(span.latency_ms))
    if span.ended_at is not None:
        return max(0.0, (span.ended_at - span.started_at).total_seconds() * 1000)
    return 0.0


def build_timeline(trace: AgentTrace) -> TraceTimeline:
    spans = sorted(trace.spans, key=lambda span: (span.started_at, span.name))
    by_id = {span.id: span for span in spans}
    children: dict = defaultdict(list)
    roots: list[Span] = []
    orphans: list[str] = []

    for span in spans:
        if span.parent_span_id is not None and span.parent_span_id in by_id:
            children[span.parent_span_id].append(span)
        else:
            roots.append(span)
            if span.parent_span_id is not None:
                orphans.append(str(span.id))

    durations = {span.id: _duration_ms(span) for span in spans}
    child_duration = {
        span_id: sum(durations[child.id] for child in kids)
        for span_id, kids in children.items()
    }
    self_ms = {
        span.id: max(0.0, durations[span.id] - child_duration.get(span.id, 0.0))
        for span in spans
    }

    memo: dict = {}

    def critical(span: Span) -> tuple[float, list[Span]]:
        if span.id in memo:
            return memo[span.id]
        best_total = self_ms[span.id]
        best_path = [span]
        for child in children.get(span.id, []):
            child_total, child_path = critical(child)
            candidate = self_ms[span.id] + child_total
            if candidate > best_total:
                best_total = candidate
                best_path = [span, *child_path]
        memo[span.id] = (best_total, best_path)
        return memo[span.id]

    critical_total = 0.0
    critical_path: list[Span] = []
    for root in roots:
        total, path = critical(root)
        if total > critical_total:
            critical_total = total
            critical_path = path

    depths: dict = {}

    def assign_depth(span: Span, depth: int) -> None:
        if span.id in depths:
            return
        depths[span.id] = depth
        for child in children.get(span.id, []):
            assign_depth(child, depth + 1)

    for root in roots:
        assign_depth(root, 0)

    reachable = set(depths)
    unreachable = [span for span in spans if span.id not in reachable]
    for span in unreachable:
        depths[span.id] = 0

    if trace.started_at and trace.ended_at:
        wall_clock_ms = max(
            0.0, (trace.ended_at - trace.started_at).total_seconds() * 1000
        )
    elif spans:
        starts = [span.started_at for span in spans]
        ends = [span.ended_at or span.started_at for span in spans]
        wall_clock_ms = max(0.0, (max(ends) - min(starts)).total_seconds() * 1000)
    else:
        wall_clock_ms = 0.0

    critical_ids = {span.id for span in critical_path}
    timeline_spans = [
        TimelineSpan(
            id=span.id,
            parent_span_id=span.parent_span_id,
            name=span.name,
            kind=span.kind,
            status=span.status,
            started_at=span.started_at,
            ended_at=span.ended_at,
            latency_ms=round(durations[span.id], 2),
            self_ms=round(self_ms[span.id], 2),
            percent_of_trace=round(
                (self_ms[span.id] / wall_clock_ms * 100) if wall_clock_ms else 0.0, 2
            ),
            depth=depths[span.id],
            on_critical_path=span.id in critical_ids,
            model=span.model,
            tokens_input=span.tokens_input,
            tokens_output=span.tokens_output,
            cost_usd=span.cost_usd,
            error=span.error,
        )
        for span in spans
    ]

    warnings: list[str] = []
    if not trace.is_complete:
        warnings.append("Trace is marked incomplete; late spans may still arrive.")
    if orphans:
        warnings.append(f"{len(orphans)} span(s) reference a missing parent span.")
    if unreachable:
        warnings.append(
            "Cycle or disconnected parent relationship detected; some spans are not reachable "
            "from a root."
        )
    if any(span.percent_of_trace > 100 for span in timeline_spans):
        warnings.append(
            "Self-time attribution exceeds wall-clock time because sibling spans overlap."
        )

    return TraceTimeline(
        trace_id=trace.id,
        wall_clock_ms=round(wall_clock_ms, 2),
        is_complete=trace.is_complete,
        critical_path=[
            CriticalPathStep(
                id=span.id,
                name=span.name,
                kind=span.kind,
                duration_ms=round(durations[span.id], 2),
                self_ms=round(self_ms[span.id], 2),
            )
            for span in critical_path
        ],
        critical_path_ms=round(critical_total, 2),
        spans=timeline_spans,
        orphans=orphans,
        warnings=warnings,
        attribution=[
            {
                "span_id": str(span.id),
                "name": span.name,
                "kind": span.kind,
                "self_ms": round(self_ms[span.id], 2),
                "percent_of_trace": round(
                    (self_ms[span.id] / wall_clock_ms * 100) if wall_clock_ms else 0.0, 2
                ),
            }
            for span in sorted(spans, key=lambda item: self_ms[item.id], reverse=True)
        ],
    )
