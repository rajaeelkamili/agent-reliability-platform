import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, ArrowUpRight, Radar, RefreshCw, ShieldCheck } from "lucide-react";
import { api, apiList } from "../lib/api";
import { fmtDate, shortId } from "../lib/format";
import { useClientPagination } from "../lib/pagination";
import { Pagination } from "../components/Pagination";import {
  Badge,
  Button,
  Card,
  EmptyState,
  PageHeader,
  PageSkeleton,
  Segmented,
  StatCard,
  Table,
  Td,
  Th,
} from "../components/ui";

type Failure = {
  id: string;
  trace_id: string | null;
  span_id: string | null;
  type: string;
  severity: string;
  description: string;
  evidence: Record<string, unknown>;
  detected_at: string;
};

type SeverityFilter = "all" | "critical" | "high" | "medium" | "low";

function severityTone(severity: string): "danger" | "warning" | "info" | "neutral" {
  switch (severity) {
    case "critical":
    case "high":
      return "danger";
    case "medium":
      return "warning";
    case "low":
      return "info";
    default:
      return "neutral";
  }
}

export default function Failures() {
  const qc = useQueryClient();
  const [severity, setSeverity] = useState<SeverityFilter>("all");
  const { data, isLoading, refetch, isFetching } = useQuery<Failure[]>({
    queryKey: ["failures"],
    queryFn: () => apiList("/failures?limit=200"),
  });
  const detect = useMutation({
    mutationFn: () => api("/failures/detect-all", { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["failures"] }),
  });

  const failures = data ?? [];
  const filtered = severity === "all" ? failures : failures.filter((f) => f.severity === severity);
  const paged = useClientPagination(filtered, 10, severity);

  if (isLoading) return <PageSkeleton />;

  const count = (value: string) => failures.filter((f) => f.severity === value).length;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Observability"
        title="Failure detection"
        description="Rule-based detection over finalized traces: failed spans and tools, failed runs, spans over 30 seconds, and uncertainty wording in model output."
        actions={
          <>
            <Button variant="secondary" onClick={() => refetch()}>
              <RefreshCw size={14} className={isFetching ? "animate-spin" : undefined} />
              Refresh
            </Button>
            <Button variant="accent" onClick={() => detect.mutate()} loading={detect.isPending}>
              {!detect.isPending && <Radar size={14} />}
              Detect all
            </Button>
          </>
        }
      />

      {detect.isError && (
        <div className="rounded-xl border border-danger-100 bg-danger-50 px-4 py-3 text-xs text-danger-700">
          {String(detect.error)}
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
        <StatCard index={0} label="Detected" value={failures.length} icon={AlertTriangle} tone="warning" hint="All severities" />
        <StatCard index={1} label="Critical" value={count("critical")} icon={AlertTriangle} tone="danger" hint="Immediate attention" />
        <StatCard index={2} label="High" value={count("high")} icon={AlertTriangle} tone="danger" hint="User-impacting" />
        <StatCard index={3} label="Medium" value={count("medium")} icon={ShieldCheck} tone="neutral" hint="Watchlist" />
      </div>

      <Card className="overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-line px-5 py-4 sm:flex-row sm:items-center">
          <Segmented<SeverityFilter>
            value={severity}
            onChange={setSeverity}
            options={[
              { value: "all", label: "All", count: failures.length },
              { value: "critical", label: "Critical", count: count("critical") },
              { value: "high", label: "High", count: count("high") },
              { value: "medium", label: "Medium", count: count("medium") },
              { value: "low", label: "Low", count: count("low") },
            ]}
          />
          <p className="text-xs text-ink-400 sm:ml-auto">
            {filtered.length} of {failures.length} findings
          </p>
        </div>

        <Table>
          <thead>
            <tr>
              <Th>Severity</Th>
              <Th>Type</Th>
              <Th>Description</Th>
              <Th>Trace</Th>
              <Th>Detected</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {paged.items.map((failure) => (
              <tr key={failure.id} className="transition-colors hover:bg-surface-subtle/70">
                <Td>
                  <Badge tone={severityTone(failure.severity)} dot>
                    {failure.severity}
                  </Badge>
                </Td>
                <Td>
                  <span className="text-xs font-medium capitalize text-ink-800">
                    {failure.type.replace(/_/g, " ")}
                  </span>
                </Td>
                <Td className="max-w-[420px] text-xs text-ink-500">{failure.description}</Td>
                <Td>
                  {failure.trace_id ? (
                    <Link
                      to={`/traces?trace=${failure.trace_id}`}
                      className="inline-flex items-center gap-1 font-mono text-xs text-accent-600 hover:text-accent-700"
                    >
                      {shortId(failure.trace_id)}
                      <ArrowUpRight size={11} />
                    </Link>
                  ) : (
                    <span className="text-xs text-ink-400">—</span>
                  )}
                </Td>
                <Td className="text-xs text-ink-400">{fmtDate(failure.detected_at)}</Td>
                <Td className="w-10">
                  <ArrowUpRight size={14} className="text-ink-200" />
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
            label="findings"
          />
        )}

        {filtered.length === 0 && (
          <div className="p-5">
            <EmptyState
              icon={ShieldCheck}
              title={failures.length === 0 ? "No failures detected" : "No findings at this severity"}
              description={
                failures.length === 0
                  ? "Run detection over finalized traces to surface tool errors, loops and latency anomalies."
                  : "Try another severity filter to inspect the remaining findings."
              }
              action={
                failures.length === 0 ? (
                  <Button variant="accent" size="sm" onClick={() => detect.mutate()} loading={detect.isPending}>
                    <Radar size={13} /> Run detection
                  </Button>
                ) : undefined
              }
            />
          </div>
        )}
      </Card>
    </div>
  );
}
