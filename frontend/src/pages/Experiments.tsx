import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  ArrowRight,
  Check,
  CircleDot,
  FlaskConical,
  GitBranch,
  ListChecks,
  Plus,
  RefreshCw,
  RotateCcw,
  Send,
  ThumbsDown,
  ThumbsUp,
  X,
  Zap,
} from "lucide-react";
import { ExperimentForm } from "../components/CreateForms";
import { api, apiList } from "../lib/api";
import { fmtDate, fmtPct, shortId } from "../lib/format";
import { useClientPagination } from "../lib/pagination";
import { Pagination } from "../components/Pagination";
import {
  Badge,
  Button,
  Card,
  Drawer,
  EmptyState,
  PageHeader,
  PageSkeleton,
  StatCard,
  StatusBadge,
  cn,
  humanize,
} from "../components/ui";

type Model = { id: string; name: string; provider: string };

type Evidence = {
  delta?: number;
  metric?: string;
  outcome?: string;
  baseline?: { score_mean?: number; accuracy?: number; cost_usd?: number; latency_ms_p50?: number; simulation?: boolean };
  candidate?: { score_mean?: number; accuracy?: number; cost_usd?: number; latency_ms_p50?: number; simulation?: boolean };
};

type Experiment = {
  id: string;
  name: string;
  status: string;
  mode: string;
  traffic_percent: number;
  metric: string;
  evaluator: string;
  min_improvement: number;
  max_regression: number;
  baseline_model_id: string | null;
  candidate_model_id: string | null;
  dataset_id: string;
  evidence: Evidence | null;
  created_by: string | null;
  approved_by: string | null;
  created_at: string;
  approved_at: string | null;
};

type ExperimentEvent = {
  id: string;
  action: string;
  actor: string;
  note: string | null;
  payload: Record<string, unknown>;
  created_at: string;
};

const lifecycle = ["draft", "pending_approval", "approved", "running", "completed"];

function Lifecycle({ status }: { status: string }) {
  const terminalBad = status === "rolled_back" || status === "rejected";
  const index = terminalBad ? 4 : lifecycle.indexOf(status);
  const current = Math.max(0, index);
  return (
    <div className="flex items-center">
      {lifecycle.map((step, i) => {
        const done = i < current;
        const active = i === current;
        return (
          <div key={step} className={cn("flex items-center", i < lifecycle.length - 1 && "flex-1")}>
            <div className="flex flex-col items-center gap-1.5">
              <span
                className={cn(
                  "grid h-6 w-6 place-items-center rounded-full text-xs font-semibold ring-1 ring-inset",
                  done && "bg-success-50 text-success-700 ring-success-100",
                  active && !terminalBad && "bg-accent-50 text-accent-700 ring-accent-200",
                  active && terminalBad && "bg-danger-50 text-danger-700 ring-danger-100",
                  !done && !active && "bg-white text-ink-400 ring-line",
                )}
              >
                {done ? <Check size={11} /> : i + 1}
              </span>
              <span className={cn("whitespace-nowrap text-xs font-medium", active ? "text-ink-700" : "text-ink-400")}>
                {humanize(step)}
              </span>
            </div>
            {i < lifecycle.length - 1 && (
              <span className={cn("mx-1 mb-4 h-px flex-1", i < current ? "bg-success-300" : "bg-line")} />
            )}
          </div>
        );
      })}
    </div>
  );
}

export default function Experiments() {
  const qc = useQueryClient();
  const [selected, setSelected] = useState<Experiment | null>(null);
  const [creating, setCreating] = useState(false);

  const { data, isLoading, refetch, isFetching } = useQuery<Experiment[]>({
    queryKey: ["experiments"],
    queryFn: () => apiList("/experiments?limit=100"),
  });
  const { data: models } = useQuery<Model[]>({ queryKey: ["models"], queryFn: () => apiList("/models") });
  const { data: events } = useQuery<{ items: ExperimentEvent[]; total: number }>({
    queryKey: ["exp-events", selected?.id],
    queryFn: () => api(`/experiments/${selected?.id}/events`),
    enabled: !!selected,
  });

  const act = useMutation({
    mutationFn: ({ id, action, body }: { id: string; action: string; body?: Record<string, unknown> }) =>
      api(`/experiments/${id}/${action}`, {
        method: "POST",
        body: body ? JSON.stringify(body) : undefined,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["experiments"] });
      if (selected) qc.invalidateQueries({ queryKey: ["exp-events", selected.id] });
    },
  });

  const experiments = data ?? [];
  const paged = useClientPagination(experiments, 8, experiments.length);

  if (isLoading) return <PageSkeleton />;

  const running = experiments.filter((e) => e.status === "running").length;
  const completed = experiments.filter((e) => e.status === "completed").length;
  const promoted = experiments.filter((e) => e.evidence?.outcome === "promoted").length;

  const modelName = (id: string | null) => {
    if (!id) return "—";
    return models?.find((m) => m.id === id)?.name ?? shortId(id, 8);
  };

  const runAction = (experiment: Experiment, action: string, body?: Record<string, unknown>) => {
    if ((action === "rollback" || action === "reject") && !window.confirm(`Confirm ${action} for “${experiment.name}”?`)) {
      return;
    }
    act.mutate({ id: experiment.id, action, body });
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Quality"
        title="Experiments"
        description="Canary and shadow rollouts with an explicit approval gate and a regression-checked promotion decision."
        actions={
          <>
            <Button variant="secondary" onClick={() => refetch()}>
              <RefreshCw size={14} className={isFetching ? "animate-spin" : undefined} />
              Refresh
            </Button>
            <Button variant="accent" onClick={() => setCreating(true)}>
              <Plus size={14} /> New experiment
            </Button>
          </>
        }
      />

      {act.isError && (
        <div className="rounded-xl border border-danger-100 bg-danger-50 px-4 py-3 text-xs text-danger-700">
          {String(act.error)}
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
        <StatCard index={0} label="Experiments" value={experiments.length} icon={FlaskConical} hint="All time" />
        <StatCard index={1} label="Running" value={running} icon={Zap} tone="warning" hint="Live canary traffic" />
        <StatCard index={2} label="Completed" value={completed} icon={Check} tone="success" hint="Evaluation finished" />
        <StatCard index={3} label="Promoted" value={promoted} icon={ThumbsUp} hint="Passed the regression gate" />
      </div>

      {experiments.length === 0 ? (
        <EmptyState
          icon={GitBranch}
          title="No experiments yet"
          description="Compare your current model with a candidate on a dataset, behind an approval gate."
        />
      ) : (
        <div className="grid gap-5 xl:grid-cols-2">
          {paged.items.map((experiment) => {
            const evidence = experiment.evidence;
            const delta = evidence?.delta;
            const deltaTone =
              delta === undefined ? "text-ink-400" : delta > 0 ? "text-success-600" : delta < 0 ? "text-danger-600" : "text-ink-400";
            return (
              <Card key={experiment.id} className="flex flex-col p-5">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <h2 className="truncate text-sm font-semibold text-ink-900">{experiment.name}</h2>
                      <Badge tone="neutral">{humanize(experiment.mode)}</Badge>
                      <Badge tone="accent">{experiment.traffic_percent}% traffic</Badge>
                    </div>
                    <p className="mt-1 text-xs text-ink-400">
                      {experiment.metric} · {experiment.evaluator} · created {fmtDate(experiment.created_at)}
                    </p>
                  </div>
                  <StatusBadge status={experiment.status} />
                </div>

                <div className="mt-4 flex items-center gap-2 rounded-xl bg-surface-subtle px-3 py-2.5">
                  <div className="min-w-0 flex-1">
                    <p className="text-xs font-semibold uppercase tracking-[0.12em] text-ink-400">Baseline</p>
                    <p className="truncate text-xs font-medium text-ink-700">{modelName(experiment.baseline_model_id)}</p>
                  </div>
                  <ArrowRight size={14} className="shrink-0 text-ink-400" />
                  <div className="min-w-0 flex-1">
                    <p className="text-xs font-semibold uppercase tracking-[0.12em] text-ink-400">Candidate</p>
                    <p className="truncate text-xs font-medium text-ink-700">{modelName(experiment.candidate_model_id)}</p>
                  </div>
                </div>

                <div className="mt-3 grid grid-cols-3 gap-2">
                  <div className="rounded-lg border border-line/70 px-3 py-2">
                    <p className="text-xs uppercase tracking-wider text-ink-400">Baseline score</p>
                    <p className="tabular mt-0.5 text-sm font-semibold text-ink-800">
                      {evidence?.baseline?.score_mean?.toFixed(3) ?? "—"}
                    </p>
                  </div>
                  <div className="rounded-lg border border-line/70 px-3 py-2">
                    <p className="text-xs uppercase tracking-wider text-ink-400">Candidate score</p>
                    <p className="tabular mt-0.5 text-sm font-semibold text-ink-800">
                      {evidence?.candidate?.score_mean?.toFixed(3) ?? "—"}
                    </p>
                  </div>
                  <div className="rounded-lg border border-line/70 px-3 py-2">
                    <p className="text-xs uppercase tracking-wider text-ink-400">Delta</p>
                    <p className={cn("tabular mt-0.5 text-sm font-semibold", deltaTone)}>
                      {delta === undefined ? "—" : `${delta > 0 ? "+" : ""}${delta.toFixed(3)}`}
                    </p>
                  </div>
                </div>

                <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs text-ink-400">
                  <Badge tone={evidence?.outcome === "promoted" ? "success" : evidence?.outcome === "rolled_back" ? "danger" : "neutral"}>
                    Gate: {evidence?.outcome ? humanize(evidence.outcome) : "Pending"}
                  </Badge>
                  <span>min improvement {fmtPct(experiment.min_improvement, 0)}</span>
                  <span>·</span>
                  <span>max regression {fmtPct(experiment.max_regression, 0)}</span>
                  {evidence?.baseline?.simulation && (
                    <Badge tone="warning" className="ml-auto">
                      simulation
                    </Badge>
                  )}
                </div>

                <div className="mt-auto flex flex-wrap items-center gap-2 border-t border-line pt-4">
                  <Button variant="ghost" size="sm" onClick={() => setSelected(experiment)}>
                    <ListChecks size={13} /> Events
                  </Button>
                  <div className="ml-auto flex flex-wrap items-center gap-2">
                    {experiment.status === "draft" && (
                      <Button size="sm" variant="secondary" onClick={() => runAction(experiment, "submit")} disabled={act.isPending}>
                        <Send size={12} /> Submit
                      </Button>
                    )}
                    {experiment.status === "pending_approval" && (
                      <>
                        <Button size="sm" variant="danger" onClick={() => runAction(experiment, "reject", { note: "Rejected from console" })} disabled={act.isPending}>
                          <ThumbsDown size={12} /> Reject
                        </Button>
                        <Button size="sm" variant="accent" onClick={() => runAction(experiment, "approve", { note: "Approved from console" })} disabled={act.isPending}>
                          <ThumbsUp size={12} /> Approve
                        </Button>
                      </>
                    )}
                    {experiment.status === "approved" && (
                      <Button size="sm" variant="accent" onClick={() => runAction(experiment, "start")} disabled={act.isPending}>
                        <Zap size={12} /> Start canary
                      </Button>
                    )}
                    {experiment.status === "running" && (
                      <>
                        <Button size="sm" variant="secondary" onClick={() => runAction(experiment, "rollback", { reason: "Rolled back from console" })} disabled={act.isPending}>
                          <RotateCcw size={12} /> Rollback
                        </Button>
                        <Button size="sm" variant="accent" onClick={() => runAction(experiment, "evaluate")} disabled={act.isPending}>
                          <CircleDot size={12} /> Evaluate
                        </Button>
                      </>
                    )}
                  </div>
                </div>
              </Card>
            );
          })}
        </div>
      )}

      {experiments.length > 0 && (
        <Pagination
          page={paged.page}
          pageSize={paged.pageSize}
          total={paged.total}
          onPage={paged.setPage}
          label="experiments"
          className="rounded-xl border border-line bg-white"
        />
      )}

      <Drawer
        open={!!selected}
        onClose={() => setSelected(null)}
        title={selected?.name ?? "Experiment"}
        subtitle={selected ? `${humanize(selected.mode)} · ${selected.traffic_percent}% traffic · ${selected.metric}` : null}
        badge={selected ? <StatusBadge status={selected.status} /> : null}
      >
        {selected && (
          <div className="space-y-5">
            <Card className="p-5">
              <Lifecycle status={selected.status} />
              {selected.evidence?.outcome && (
                <div className="mt-4 flex items-center justify-between rounded-xl bg-surface-subtle px-3.5 py-2.5">
                  <span className="text-xs text-ink-500">Regression gate outcome</span>
                  <Badge
                    tone={
                      selected.evidence.outcome === "promoted"
                        ? "success"
                        : selected.evidence.outcome === "rolled_back"
                          ? "danger"
                          : "warning"
                    }
                  >
                    {humanize(selected.evidence.outcome)}
                  </Badge>
                </div>
              )}
            </Card>

            <div className="grid grid-cols-2 gap-3">
              <div className="rounded-xl border border-line/70 bg-white px-3.5 py-3">
                <p className="text-xs uppercase tracking-wider text-ink-400">Baseline</p>
                <p className="mt-0.5 truncate text-xs font-semibold text-ink-800">{modelName(selected.baseline_model_id)}</p>
                <p className="tabular mt-1 text-xs text-ink-400">
                  score {selected.evidence?.baseline?.score_mean?.toFixed(3) ?? "—"} · cost{" "}
                  {selected.evidence?.baseline?.cost_usd !== undefined ? `$${selected.evidence.baseline.cost_usd.toFixed(6)}` : "—"}
                </p>
              </div>
              <div className="rounded-xl border border-line/70 bg-white px-3.5 py-3">
                <p className="text-xs uppercase tracking-wider text-ink-400">Candidate</p>
                <p className="mt-0.5 truncate text-xs font-semibold text-ink-800">{modelName(selected.candidate_model_id)}</p>
                <p className="tabular mt-1 text-xs text-ink-400">
                  score {selected.evidence?.candidate?.score_mean?.toFixed(3) ?? "—"} · cost{" "}
                  {selected.evidence?.candidate?.cost_usd !== undefined ? `$${selected.evidence.candidate.cost_usd.toFixed(6)}` : "—"}
                </p>
              </div>
            </div>

            <Card className="overflow-hidden">
              <div className="flex items-center justify-between border-b border-line px-5 py-4">
                <div>
                  <h3 className="text-sm font-semibold text-ink-800">Audit trail</h3>
                  <p className="mt-0.5 text-xs text-ink-400">{events?.total ?? 0} lifecycle events</p>
                </div>
                <Badge tone="neutral">append-only</Badge>
              </div>
              <div className="p-5">
                <ol className="relative space-y-4 border-l border-line pl-5">
                  {(events?.items ?? []).map((event) => (
                    <li key={event.id} className="relative">
                      <span className="absolute -left-[26px] top-1 grid h-3 w-3 place-items-center rounded-full border-2 border-white bg-accent-400 ring-1 ring-accent-100" />
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="text-xs font-semibold text-ink-800">{humanize(event.action)}</p>
                        <span className="text-xs text-ink-400">by {event.actor}</span>
                        <span className="ml-auto text-xs text-ink-400">{fmtDate(event.created_at)}</span>
                      </div>
                      {event.note && <p className="mt-0.5 text-xs text-ink-500">{event.note}</p>}
                      {Object.keys(event.payload ?? {}).length > 0 && (
                        <pre className="mt-1.5 overflow-x-auto rounded-lg bg-surface-subtle px-2.5 py-1.5 text-xs text-ink-400">
                          {JSON.stringify(event.payload)}
                        </pre>
                      )}
                    </li>
                  ))}
                  {(events?.items ?? []).length === 0 && (
                    <li className="text-xs text-ink-400">No events recorded yet.</li>
                  )}
                </ol>
              </div>
            </Card>

            <div className="flex items-center justify-between rounded-xl border border-line bg-white px-3.5 py-2.5 text-xs text-ink-400">
              <span>Experiment ID</span>
              <code className="font-mono text-xs text-ink-500">{selected.id}</code>
            </div>

            {selected.status === "pending_approval" && (
              <div className="flex items-center gap-2">
                <Button
                  variant="danger"
                  className="flex-1"
                  onClick={() => runAction(selected, "reject", { note: "Rejected from console" })}
                  disabled={act.isPending}
                >
                  <X size={13} /> Reject
                </Button>
                <Button
                  variant="accent"
                  className="flex-1"
                  onClick={() => runAction(selected, "approve", { note: "Approved from console" })}
                  disabled={act.isPending}
                >
                  <ThumbsUp size={13} /> Approve
                </Button>
              </div>
            )}
          </div>
        )}
      </Drawer>
      {creating && <ExperimentForm onClose={() => setCreating(false)} />}
    </div>
  );
}
