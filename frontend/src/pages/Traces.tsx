import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  Activity,
  ChevronRight,
  Clock,
  GitBranch,
  Layers,
  Plus,
  RefreshCw,
  SearchX,
  Timer,
  Zap,
} from "lucide-react";
import { api } from "../lib/api";
import { durationMs, fmtDate, fmtMoney, fmtMs, fmtNumber, fmtPct, relTime } from "../lib/format";
import { useClientPagination } from "../lib/pagination";
import { Pagination } from "../components/Pagination";
import {
  Badge,
  Button,
  Card,
  CopyButton,
  Drawer,
  EmptyState,
  PageHeader,
  PageSkeleton,
  SearchInput,
  Segmented,
  StatusBadge,
  Table,
  Td,
  Th,
  cn,
} from "../components/ui";

type Trace = {
  id: string;
  agent_name: string;
  status: string;
  started_at: string;
  ended_at: string | null;
  total_tokens: number;
  total_cost_usd: number;
  is_complete: boolean;
  metadata: Record<string, unknown>;
};

type TimelineSpan = {
  id: string;
  parent_span_id: string | null;
  name: string;
  kind: string;
  status: string;
  started_at: string;
  latency_ms: number;
  self_ms: number;
  percent_of_trace: number;
  depth: number;
  on_critical_path: boolean;
  model: string | null;
  tokens_input: number;
  tokens_output: number;
  cost_usd: number;
  error: string | null;
};

type Timeline = {
  wall_clock_ms: number;
  critical_path_ms: number;
  spans: TimelineSpan[];
  warnings: string[];
};

type TraceDetail = Trace & {
  spans: (TimelineSpan & { input: unknown; output: unknown; attributes: Record<string, unknown> })[];
};

type StatusFilter = "all" | "completed" | "failed" | "running";

function kindTone(kind: string): "accent" | "success" | "info" | "warning" | "neutral" {
  switch (kind) {
    case "llm":
      return "info";
    case "tool":
      return "success";
    case "retrieval":
      return "warning";
    case "agent":
      return "accent";
    default:
      return "neutral";
  }
}

function spanBar(kind: string, status: string, critical: boolean) {
  if (status === "error") return "bg-danger-500";
  if (critical) return "bg-accent-500";
  switch (kind) {
    case "llm":
      return "bg-sky-400";
    case "tool":
      return "bg-success-500";
    case "retrieval":
      return "bg-warning-400";
    case "agent":
      return "bg-accent-400";
    default:
      return "bg-ink-300";
  }
}

function MiniStat({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="rounded-xl border border-line/70 bg-white px-3.5 py-3">
      <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-ink-300">{label}</p>
      <p className={cn("tabular mt-1 text-sm font-semibold text-ink-800", mono && "font-mono text-xs")}>{value}</p>
    </div>
  );
}

export default function Traces() {
  const qc = useQueryClient();
  const [searchParams] = useSearchParams();
  const [selected, setSelected] = useState<string | null>(searchParams.get("trace"));
  const [expandedSpan, setExpandedSpan] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<StatusFilter>("all");

  const { data, isLoading, refetch, isFetching } = useQuery<{ items: Trace[]; total: number }>({
    queryKey: ["traces"],
    queryFn: () => api("/traces?limit=100"),
  });
  const { data: detail, isLoading: detailLoading } = useQuery<TraceDetail>({
    queryKey: ["trace", selected],
    queryFn: () => api(`/traces/${selected}`),
    enabled: !!selected,
  });
  const { data: timeline } = useQuery<Timeline>({
    queryKey: ["timeline", selected],
    queryFn: () => api(`/traces/${selected}/timeline`),
    enabled: !!selected,
  });

  const seed = useMutation({
    mutationFn: async () => {
      const t0 = Date.now() - 250;
      const at = (offsetMs: number) => new Date(t0 + offsetMs).toISOString();
      const trace = await api<Trace>("/traces", {
        method: "POST",
        body: JSON.stringify({
          agent_name: "demo-agent",
          status: "running",
          started_at: at(0),
          metadata: { source: "ui" },
        }),
      });
      const retrieve = await api<{ id: string }>("/traces/spans", {
        method: "POST",
        body: JSON.stringify({
          trace_id: trace.id,
          name: "retrieve",
          kind: "retrieval",
          status: "ok",
          started_at: at(0),
          ended_at: at(40),
          latency_ms: 40,
          input: { query: "refund policy" },
          output: { documents: 2 },
        }),
      });
      const llm = await api<{ id: string }>("/traces/spans", {
        method: "POST",
        body: JSON.stringify({
          trace_id: trace.id,
          parent_span_id: retrieve.id,
          name: "llm_call",
          kind: "llm",
          status: "ok",
          started_at: at(40),
          ended_at: at(120),
          latency_ms: 80,
          tokens_input: 820,
          tokens_output: 210,
          cost_usd: 0.0009,
          model: "gpt-4o-mini",
          input: { prompt: "Summarize the refund policy" },
          output: { text: "Refunds are available within 30 days." },
        }),
      });
      await api("/traces/spans", {
        method: "POST",
        body: JSON.stringify({
          trace_id: trace.id,
          parent_span_id: llm.id,
          name: "tool_search",
          kind: "tool",
          status: "ok",
          started_at: at(120),
          ended_at: at(150),
          latency_ms: 30,
          input: { q: "refund" },
          output: { results: 3 },
        }),
      });
      await api(`/traces/${trace.id}/finalize`, { method: "POST" });
      await api(`/traces/${trace.id}/detect-failures`, { method: "POST" });
      return trace;
    },
    onSuccess: (trace) => {
      qc.invalidateQueries({ queryKey: ["traces"] });
      qc.invalidateQueries({ queryKey: ["summary"] });
      setSelected(trace.id);
    },
  });

  const items = data?.items ?? [];
  const filtered = items.filter((trace) => {
    const matchesStatus = status === "all" || trace.status === status;
    const needle = query.trim().toLowerCase();
    const matchesQuery =
      needle.length === 0 ||
      trace.agent_name.toLowerCase().includes(needle) ||
      trace.id.toLowerCase().includes(needle);
    return matchesStatus && matchesQuery;
  });
  const paged = useClientPagination(filtered, 12, `${status}:${query}`);

  if (isLoading) return <PageSkeleton />;

  const counts = {
    all: items.length,
    completed: items.filter((t) => t.status === "completed").length,
    failed: items.filter((t) => t.status === "failed").length,
    running: items.filter((t) => t.status === "running").length,
  };

  const spans = timeline?.spans ?? [];
  const traceStart = spans.length ? Math.min(...spans.map((s) => new Date(s.started_at).getTime())) : 0;
  const wall = Math.max(timeline?.wall_clock_ms ?? 0, 0.001);
  const ticks = [0, 0.25, 0.5, 0.75, 1];
  const fullSpan = detail?.spans?.find((s) => s.id === expandedSpan);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Observability"
        title="Traces"
        description="End-to-end agent executions with span-level latency, critical path and cost attribution."
        actions={
          <>
            <Button variant="secondary" onClick={() => refetch()}>
              <RefreshCw size={14} className={isFetching ? "animate-spin" : undefined} />
              Refresh
            </Button>
            <Button variant="accent" onClick={() => seed.mutate()} loading={seed.isPending}>
              {!seed.isPending && <Plus size={14} />}
              Create demo trace
            </Button>
          </>
        }
      />

      {seed.isError && (
        <div className="rounded-xl border border-danger-100 bg-danger-50 px-4 py-3 text-xs text-danger-700">
          {String(seed.error)}
        </div>
      )}

      <Card className="overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-line px-5 py-4 lg:flex-row lg:items-center">
          <SearchInput
            value={query}
            onChange={setQuery}
            placeholder="Search agent or trace ID…"
            className="lg:w-72"
          />
          <Segmented<StatusFilter>
            value={status}
            onChange={setStatus}
            options={[
              { value: "all", label: "All", count: counts.all },
              { value: "completed", label: "Completed", count: counts.completed },
              { value: "failed", label: "Failed", count: counts.failed },
              { value: "running", label: "Running", count: counts.running },
            ]}
          />
          <p className="text-xs text-ink-300 lg:ml-auto">
            {filtered.length} of {items.length} traces
          </p>
        </div>

        <Table>
          <thead>
            <tr>
              <Th>Agent</Th>
              <Th>Status</Th>
              <Th>Trace ID</Th>
              <Th>Started</Th>
              <Th className="text-right">Duration</Th>
              <Th className="text-right">Tokens</Th>
              <Th className="text-right">Cost</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {paged.items.map((trace) => (
              <tr
                key={trace.id}
                onClick={() => {
                  setSelected(trace.id);
                  setExpandedSpan(null);
                }}
                className="group cursor-pointer transition-colors hover:bg-surface-subtle/70"
              >
                <Td>
                  <div className="flex items-center gap-2.5">
                    <span className="grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-accent-50 text-[10px] font-bold text-accent-600">
                      {trace.agent_name.slice(0, 2).toUpperCase()}
                    </span>
                    <div className="min-w-0">
                      <p className="truncate font-medium text-ink-800">{trace.agent_name}</p>
                      {trace.metadata?.scenario ? (
                        <p className="truncate text-[10px] text-ink-300">{String(trace.metadata.scenario)}</p>
                      ) : null}
                    </div>
                  </div>
                </Td>
                <Td>
                  <StatusBadge status={trace.status} />
                </Td>
                <Td>
                  <span className="flex items-center gap-1">
                    <code className="font-mono text-[11px] text-ink-400">{trace.id.slice(0, 8)}</code>
                    <CopyButton value={trace.id} />
                  </span>
                </Td>
                <Td>
                  <span className="text-xs text-ink-400" title={fmtDate(trace.started_at)}>
                    {relTime(trace.started_at)}
                  </span>
                </Td>
                <Td className="tabular text-right text-xs">{fmtMs(durationMs(trace.started_at, trace.ended_at))}</Td>
                <Td className="tabular text-right text-xs">{fmtNumber(trace.total_tokens)}</Td>
                <Td className="tabular text-right text-xs">{fmtMoney(trace.total_cost_usd, 4)}</Td>
                <Td className="w-10">
                  <ChevronRight size={15} className="text-ink-200 transition-colors group-hover:text-ink-400" />
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>

        {filtered.length > 0 && (
          <Pagination
            page={paged.page}
            pageSize={paged.pageSize}
            total={paged.total}
            onPage={paged.setPage}
            label="traces"
          />
        )}

        {filtered.length === 0 && (
          <div className="p-5">
            <EmptyState
              icon={SearchX}
              title="No matching traces"
              description="Try a different search or status filter, or create a demo trace to explore the timeline."
            />
          </div>
        )}
      </Card>

      <Drawer
        open={!!selected}
        onClose={() => setSelected(null)}
        title={detail?.agent_name ?? "Trace"}
        subtitle={
          selected ? (
            <span className="flex items-center gap-1">
              <span className="font-mono">{selected}</span>
              <CopyButton value={selected} />
            </span>
          ) : null
        }
        badge={detail ? <StatusBadge status={detail.status} /> : null}
      >
        {detailLoading || !detail || !timeline ? (
          <div className="space-y-4">
            <div className="h-24 animate-pulse rounded-xl bg-ink-100" />
            <div className="h-64 animate-pulse rounded-xl bg-ink-100" />
          </div>
        ) : (
          <div className="space-y-5">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              <MiniStat label="Wall clock" value={fmtMs(timeline.wall_clock_ms)} />
              <MiniStat label="Critical path" value={fmtMs(timeline.critical_path_ms)} />
              <MiniStat label="Spans" value={fmtNumber(detail.spans.length)} />
              <MiniStat label="Tokens" value={fmtNumber(detail.total_tokens)} />
              <MiniStat label="Cost" value={fmtMoney(detail.total_cost_usd, 4)} />
              <MiniStat label="Started" value={fmtDate(detail.started_at)} />
            </div>

            {timeline.warnings.length > 0 && (
              <div className="rounded-xl border border-warning-100 bg-warning-50 px-3.5 py-2.5 text-[11px] text-warning-700">
                {timeline.warnings.join(" · ")}
              </div>
            )}

            <Card className="p-5">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <h3 className="text-sm font-semibold text-ink-800">Timeline waterfall</h3>
                  <p className="mt-0.5 text-xs text-ink-400">
                    {spans.length} spans · critical path highlighted
                  </p>
                </div>
                <Badge tone="accent">
                  <Zap size={11} />{" "}
                  {fmtPct(Math.min(1, timeline.critical_path_ms / Math.max(wall, 0.001)), 0)} critical
                </Badge>
              </div>

              <div className="mt-4 flex items-center gap-2 pl-40 pr-16">
                {ticks.map((tick) => (
                  <span
                    key={tick}
                    className="tabular flex-1 text-[9px] text-ink-300"
                    style={{ textAlign: tick === 0 ? "left" : tick === 1 ? "right" : "center" }}
                  >
                    {fmtMs(wall * tick)}
                  </span>
                ))}
              </div>

              <div className="mt-1 space-y-1">
                {spans.map((span) => {
                  const start = new Date(span.started_at).getTime();
                  const left = Math.max(0, Math.min(100, ((start - traceStart) / wall) * 100));
                  const width = Math.max(0.6, (span.latency_ms / wall) * 100);
                  const isExpanded = expandedSpan === span.id;
                  return (
                    <div key={span.id}>
                      <button
                        onClick={() => setExpandedSpan(isExpanded ? null : span.id)}
                        className={cn(
                          "flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left transition-colors hover:bg-surface-subtle",
                          isExpanded && "bg-surface-subtle",
                        )}
                      >
                        <div
                          className="flex w-36 shrink-0 items-center gap-1.5 overflow-hidden"
                          style={{ paddingLeft: `${span.depth * 12}px` }}
                        >
                          {span.on_critical_path && <Zap size={10} className="shrink-0 text-accent-500" />}
                          <span className="truncate text-[11px] font-medium text-ink-700" title={span.name}>
                            {span.name}
                          </span>
                        </div>
                        <div className="relative h-5 flex-1 overflow-hidden rounded bg-ink-100/60">
                          <div
                            className={cn("absolute top-0 h-5 rounded", spanBar(span.kind, span.status, span.on_critical_path))}
                            style={{ left: `${left}%`, width: `${width}%` }}
                            title={`${span.latency_ms} ms · self ${span.self_ms} ms`}
                          />
                        </div>
                        <span className="tabular w-16 shrink-0 text-right text-[10px] text-ink-400">
                          {fmtMs(span.latency_ms)}
                        </span>
                      </button>

                      {isExpanded && fullSpan && (
                        <div className="ml-[152px] mr-2 mb-2 mt-1 rounded-xl border border-line bg-white p-3">
                          <div className="flex flex-wrap items-center gap-2">
                            <Badge tone={kindTone(span.kind)}>{span.kind}</Badge>
                            <StatusBadge status={span.status} />
                            {span.model && <Badge tone="neutral">{span.model}</Badge>}
                            <span className="tabular ml-auto text-[10px] text-ink-300">
                              self {fmtMs(span.self_ms)} · {span.percent_of_trace.toFixed(1)}% of trace
                            </span>
                          </div>
                          {span.error && (
                            <p className="mt-2 rounded-lg bg-danger-50 px-2.5 py-1.5 text-[11px] text-danger-700">
                              {span.error}
                            </p>
                          )}
                          <div className="mt-2 grid grid-cols-2 gap-2">
                            <div>
                              <p className="mb-1 text-[9px] font-semibold uppercase tracking-wider text-ink-300">Input</p>
                              <pre className="max-h-32 overflow-auto rounded-lg bg-surface-subtle p-2 text-[10px] leading-relaxed text-ink-500">
                                {JSON.stringify(fullSpan.input, null, 2)}
                              </pre>
                            </div>
                            <div>
                              <p className="mb-1 text-[9px] font-semibold uppercase tracking-wider text-ink-300">Output</p>
                              <pre className="max-h-32 overflow-auto rounded-lg bg-surface-subtle p-2 text-[10px] leading-relaxed text-ink-500">
                                {JSON.stringify(fullSpan.output, null, 2)}
                              </pre>
                            </div>
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>

              <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-line pt-3 text-[10px] text-ink-400">
                <span className="flex items-center gap-1"><span className="h-1.5 w-3 rounded-full bg-accent-500" /> Critical path</span>
                <span className="flex items-center gap-1"><span className="h-1.5 w-3 rounded-full bg-sky-400" /> LLM</span>
                <span className="flex items-center gap-1"><span className="h-1.5 w-3 rounded-full bg-success-500" /> Tool</span>
                <span className="flex items-center gap-1"><span className="h-1.5 w-3 rounded-full bg-warning-400" /> Retrieval</span>
                <span className="flex items-center gap-1"><span className="h-1.5 w-3 rounded-full bg-danger-500" /> Error</span>
              </div>
            </Card>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="flex items-center gap-2 rounded-xl border border-line/70 bg-white px-3.5 py-3">
                <Clock size={15} className="text-ink-300" />
                <div>
                  <p className="text-[10px] uppercase tracking-wider text-ink-300">Ended</p>
                  <p className="text-xs font-medium text-ink-700">{fmtDate(detail.ended_at)}</p>
                </div>
              </div>
              <div className="flex items-center gap-2 rounded-xl border border-line/70 bg-white px-3.5 py-3">
                <Layers size={15} className="text-ink-300" />
                <div>
                  <p className="text-[10px] uppercase tracking-wider text-ink-300">Warnings</p>
                  <p className="text-xs font-medium text-ink-700">{timeline.warnings.length}</p>
                </div>
              </div>
              <div className="flex items-center gap-2 rounded-xl border border-line/70 bg-white px-3.5 py-3">
                <GitBranch size={15} className="text-ink-300" />
                <div>
                  <p className="text-[10px] uppercase tracking-wider text-ink-300">Complete</p>
                  <p className="text-xs font-medium text-ink-700">{detail.is_complete ? "Yes" : "No"}</p>
                </div>
              </div>
            </div>

            <details className="rounded-xl border border-line bg-white">
              <summary className="cursor-pointer list-none px-4 py-3 text-xs font-medium text-ink-500 hover:text-ink-800">
                Raw trace payload
              </summary>
              <pre className="max-h-80 overflow-auto border-t border-line bg-surface-subtle p-4 text-[10px] leading-relaxed text-ink-500">
                {JSON.stringify(detail, null, 2)}
              </pre>
            </details>
          </div>
        )}
      </Drawer>

      <div className="flex items-center gap-2 text-[11px] text-ink-300">
        <Activity size={12} />
        Span parents are logical references — child spans may arrive before their parents.
        <span className="ml-auto flex items-center gap-1"><Timer size={12} /> durations are wall-clock</span>
      </div>
    </div>
  );
}
