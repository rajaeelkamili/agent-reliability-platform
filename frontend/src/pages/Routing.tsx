import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ArrowRight, Check, CircleSlash, Route as RouteIcon, Sparkles, X } from "lucide-react";
import { api, apiList } from "../lib/api";
import { fmtDate, fmtMoney, fmtMs, shortId } from "../lib/format";
import { usePagedQuery } from "../lib/pagination";
import { Pagination } from "../components/Pagination";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  PageHeader,
  StatusBadge,
  Table,
  Td,
  Th,
  cn,
} from "../components/ui";

type Candidate = {
  model: string;
  model_id: string;
  score: number;
  quality: number | null;
  eligible: boolean;
  reasons: string[];
  latency_source: string;
  quality_source: string;
  estimated_cost_usd: number;
  estimated_latency_ms: number;
};

type Decision = {
  id: string;
  task: string;
  constraints: Record<string, number>;
  chosen_model_id: string;
  reason: string;
  estimated_cost_usd: number;
  estimated_latency_ms: number;
  policy_version: string;
  evidence: {
    selected: Candidate;
    candidates: Candidate[];
    constraint_relaxation: string;
  };
  created_at: string;
};

function evidenceLabel(candidate: Candidate) {
  const quality =
    candidate.quality === null
      ? "Quality not measured"
      : `Quality ${candidate.quality.toFixed(2)} (benchmark)`;
  const latency =
    candidate.latency_source === "benchmark_p50" ? "latency measured" : "latency estimated from tags";
  return `${quality} · ${latency}`;
}

export default function Routing() {
  const qc = useQueryClient();
  const [task, setTask] = useState("Summarize a long document");
  const [maxCost, setMaxCost] = useState("");
  const [minQuality, setMinQuality] = useState("");
  const [maxLatency, setMaxLatency] = useState("");
  const [result, setResult] = useState<Decision | null>(null);

  const decisions = usePagedQuery<Decision>(["routing-decisions"], "/routing/decisions", 10);
  const { data: models } = useQuery<{ id: string; name: string; model_id: string }[]>({
    queryKey: ["models"],
    queryFn: () => apiList("/models"),
  });

  const decide = useMutation({
    mutationFn: () =>
      api<Decision>("/routing/decide", {
        method: "POST",
        body: JSON.stringify({
          task,
          constraints: {
            ...(maxCost ? { max_cost_usd: Number(maxCost) } : {}),
            ...(minQuality ? { min_quality: Number(minQuality) } : {}),
            ...(maxLatency ? { max_latency_ms: Number(maxLatency) } : {}),
          },
        }),
      }),
    onSuccess: (decision) => {
      setResult(decision);
      qc.invalidateQueries({ queryKey: ["routing-decisions"] });
    },
  });

  const selected = result?.evidence?.selected;
  const candidates = [...(result?.evidence?.candidates ?? [])].sort(
    (a, b) => Number(b.eligible) - Number(a.eligible) || b.score - a.score,
  );
  const eligible = candidates.filter((candidate) => candidate.eligible).length;
  const modelLabel = (model: string, modelId?: string) => {
    const match = models?.find((entry) => entry.id === modelId || entry.model_id === model);
    return match?.name ?? model;
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Efficiency"
        title="Intelligent routing"
        description="Constraint-aware model selection using real benchmark results when they exist. Simulated runs are ignored, missing measurements are labelled, and constraints are never relaxed."
        actions={
          result && (
            <Button variant="secondary" onClick={() => setResult(null)}>
              <X size={14} /> Clear result
            </Button>
          )
        }
      />

      <div className="grid gap-5 xl:grid-cols-12">
        <Card className="p-5 xl:col-span-5">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold text-ink-800">Route a task</h2>
              <p className="mt-0.5 text-xs text-ink-400">Describe the workload and optional hard constraints.</p>
            </div>
            <Badge tone="neutral">routing-v2</Badge>
          </div>

          <label className="mt-4 block space-y-1.5">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-ink-300">Task</span>
            <textarea
              value={task}
              onChange={(e) => setTask(e.target.value)}
              rows={3}
              className="w-full resize-none rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink-800 placeholder:text-ink-300 focus:border-accent-400 focus:outline-none focus:ring-2 focus:ring-accent-100"
              placeholder="Describe the workload…"
            />
          </label>

          <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
            <label className="space-y-1.5">
              <span className="text-[10px] font-semibold uppercase tracking-wider text-ink-300">Max cost $</span>
              <input
                value={maxCost}
                onChange={(e) => setMaxCost(e.target.value)}
                className="field"
                placeholder="0.01"
                inputMode="decimal"
              />
            </label>
            <label className="space-y-1.5">
              <span className="text-[10px] font-semibold uppercase tracking-wider text-ink-300">Min quality</span>
              <input
                value={minQuality}
                onChange={(e) => setMinQuality(e.target.value)}
                className="field"
                placeholder="0.80"
                inputMode="decimal"
              />
            </label>
            <label className="space-y-1.5">
              <span className="text-[10px] font-semibold uppercase tracking-wider text-ink-300">Max latency ms</span>
              <input
                value={maxLatency}
                onChange={(e) => setMaxLatency(e.target.value)}
                className="field"
                placeholder="5000"
                inputMode="numeric"
              />
            </label>
          </div>

          {decide.isError && (
            <p className="mt-3 rounded-lg bg-danger-50 px-3 py-2 text-[11px] text-danger-700">{String(decide.error)}</p>
          )}

          <Button
            variant="accent"
            className="mt-4 w-full"
            onClick={() => decide.mutate()}
            loading={decide.isPending}
            disabled={!task.trim()}
          >
            {!decide.isPending && <RouteIcon size={14} />}
            Select best model
          </Button>
          <p className="mt-2 text-center text-[10px] text-ink-300">
            Hard constraints filter candidates; they are never silently relaxed.
          </p>
        </Card>

        <div className="xl:col-span-7">
          {!result ? (
            <Card className="flex h-full items-center justify-center p-6">
              <EmptyState
                icon={RouteIcon}
                title="No routing decision yet"
                description="Submit a task to see the selected model, its evidence and every eligible candidate."
                className="border-0 bg-transparent"
              />
            </Card>
          ) : (
            <Card className="p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-ink-300">Selected model</p>
                  <div className="mt-1 flex items-center gap-2">
                    <span className="grid h-8 w-8 place-items-center rounded-lg bg-accent-50 text-accent-600">
                      <Sparkles size={15} />
                    </span>
                    <h2 className="text-lg font-semibold tracking-tight text-ink-900">
                      {selected ? modelLabel(selected.model, selected.model_id) : "—"}
                    </h2>
                  </div>
                </div>
                <div className="flex items-center gap-1.5">
                  <Badge tone={result.evidence.constraint_relaxation === "none" ? "success" : "warning"}>
                    relaxation: {result.evidence.constraint_relaxation}
                  </Badge>
                  <StatusBadge status={eligible > 0 ? "ok" : "failed"} />
                </div>
              </div>

              <p className="mt-3 rounded-xl bg-surface-subtle px-3.5 py-3 text-xs leading-relaxed text-ink-500">
                {result.reason}
              </p>

              <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="rounded-xl border border-line/70 px-3 py-2.5">
                  <p className="text-[9px] uppercase tracking-wider text-ink-300">Score</p>
                  <p className="tabular mt-0.5 text-sm font-semibold text-ink-800">{selected?.score.toFixed(3) ?? "—"}</p>
                </div>
                <div className="rounded-xl border border-line/70 px-3 py-2.5">
                  <p className="text-[9px] uppercase tracking-wider text-ink-300">Est. cost</p>
                  <p className="tabular mt-0.5 text-sm font-semibold text-ink-800">{fmtMoney(result.estimated_cost_usd, 4)}</p>
                </div>
                <div className="rounded-xl border border-line/70 px-3 py-2.5">
                  <p className="text-[9px] uppercase tracking-wider text-ink-300">Est. latency</p>
                  <p className="tabular mt-0.5 text-sm font-semibold text-ink-800">{fmtMs(result.estimated_latency_ms)}</p>
                </div>
                <div className="rounded-xl border border-line/70 px-3 py-2.5">
                  <p className="text-[9px] uppercase tracking-wider text-ink-300">Eligible</p>
                  <p className="tabular mt-0.5 text-sm font-semibold text-ink-800">
                    {eligible}/{candidates.length}
                  </p>
                </div>
              </div>

              <div className="mt-5">
                <div className="mb-2 flex items-center justify-between">
                  <h3 className="text-xs font-semibold text-ink-700">Candidates</h3>
                  <span className="text-[10px] text-ink-300">ranked by score</span>
                </div>
                <div className="space-y-1.5">
                  {candidates.map((candidate) => {
                    const isSelected = candidate.model_id === result.chosen_model_id;
                    return (
                      <div
                        key={candidate.model_id}
                        className={cn(
                          "flex items-center gap-3 rounded-xl border px-3 py-2.5",
                          isSelected ? "border-accent-200 bg-accent-50/40" : "border-line/70 bg-white",
                          !candidate.eligible && "opacity-70",
                        )}
                      >
                        <span
                          className={cn(
                            "grid h-6 w-6 shrink-0 place-items-center rounded-md",
                            candidate.eligible ? "bg-success-50 text-success-600" : "bg-ink-100 text-ink-400",
                          )}
                        >
                          {candidate.eligible ? <Check size={12} /> : <CircleSlash size={12} />}
                        </span>
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-1.5">
                            <p className="truncate text-xs font-medium text-ink-800">
                              {modelLabel(candidate.model, candidate.model_id)}
                            </p>
                            {isSelected && <Badge tone="accent">selected</Badge>}
                          </div>
                          <p className="truncate text-[10px] text-ink-400">
                            {candidate.reasons.length > 0 ? candidate.reasons.join(" · ") : "All constraints satisfied"}
                          </p>
                          <p className="truncate text-[10px] text-ink-300">
                            {evidenceLabel(candidate)}
                          </p>
                        </div>
                        <div className="hidden text-right sm:block">
                          <p className="tabular text-[10px] text-ink-400">{fmtMoney(candidate.estimated_cost_usd, 4)}</p>
                          <p className="tabular text-[10px] text-ink-300">{fmtMs(candidate.estimated_latency_ms)}</p>
                        </div>
                        <span className="tabular w-12 text-right text-xs font-semibold text-ink-800">
                          {candidate.score.toFixed(3)}
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>

              <p className="mt-3 text-[10px] text-ink-300">
                Policy {result.policy_version} · decision {shortId(result.id)} · {fmtDate(result.created_at)}
              </p>
            </Card>
          )}
        </div>
      </div>

      <Card className="overflow-hidden">
        <CardHeader
          title="Decision history"
          description={`${decisions.total} recorded decisions`}
          action={<Badge tone="neutral">auditable</Badge>}
          className="pb-4"
        />
        <Table>
          <thead>
            <tr>
              <Th>Task</Th>
              <Th>Chosen model</Th>
              <Th>Reason</Th>
              <Th className="text-right">Est. cost</Th>
              <Th className="text-right">Est. latency</Th>
              <Th>Created</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {(decisions.data?.items ?? []).map((decision) => {
              const candidate = decision.evidence?.selected;
              return (
                <tr
                  key={decision.id}
                  onClick={() => setResult(decision)}
                  className="cursor-pointer transition-colors hover:bg-surface-subtle/70"
                >
                  <Td className="max-w-[220px] truncate text-xs font-medium text-ink-800">{decision.task}</Td>
                  <Td className="text-xs">
                    {candidate ? modelLabel(candidate.model, decision.chosen_model_id) : shortId(decision.chosen_model_id)}
                  </Td>
                  <Td className="max-w-[320px] truncate text-[11px] text-ink-400">{decision.reason}</Td>
                  <Td className="tabular text-right text-xs">{fmtMoney(decision.estimated_cost_usd, 4)}</Td>
                  <Td className="tabular text-right text-xs">{fmtMs(decision.estimated_latency_ms)}</Td>
                  <Td className="text-xs text-ink-400">{fmtDate(decision.created_at)}</Td>
                  <Td className="w-10">
                    <ArrowRight size={14} className="text-ink-300" />
                  </Td>
                </tr>
              );
            })}
          </tbody>
        </Table>
        {(decisions.data?.items.length ?? 0) > 0 && (
          <Pagination
            page={decisions.page}
            pageSize={decisions.pageSize}
            total={decisions.total}
            onPage={decisions.setPage}
            label="decisions"
          />
        )}
        {(decisions.data?.items.length ?? 0) === 0 && (
          <div className="p-5">
            <EmptyState
              icon={RouteIcon}
              title="No routing decisions"
              description="Route your first task to build an auditable decision history."
            />
          </div>
        )}
      </Card>
    </div>
  );
}
