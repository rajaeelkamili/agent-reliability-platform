import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import {
  BarChart3,
  Check,
  Cpu,
  Play,
  Scale,
  Plus,
  RefreshCw,
  Trophy,
} from "lucide-react";
import { api, apiList } from "../lib/api";
import { fmtDate, fmtMoney, fmtMs, fmtNumber, fmtPct, shortId } from "../lib/format";
import { usePagedQuery } from "../lib/pagination";
import { Pagination } from "../components/Pagination";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  PageHeader,
  PageSkeleton,
  StatusBadge,
  Table,
  Td,
  Th,
  buttonClass,
  cn,
} from "../components/ui";

type Dataset = { id: string; name: string; version: number };
type Model = { id: string; name: string; provider: string };

type BenchRun = {
  id: string;
  name: string;
  dataset: string;
  dataset_hash: string | null;
  status: string;
  config: {
    seed?: number;
    trials?: number;
    evaluator?: string;
    model_ids?: string[];
    temperature?: number;
    provider_mode?: string;
  };
  created_at: string;
  completed_at: string | null;
};

type BenchResult = {
  id: string;
  model_id: string;
  accuracy: number;
  score_mean: number;
  score_ci95_low: number;
  score_ci95_high: number;
  latency_ms_p50: number;
  latency_ms_p95: number;
  latency_ms_p99: number;
  tokens_total: number;
  cost_usd: number;
  samples: number;
  trials: number;
  errors: number;
  simulation: boolean;
};

export default function Benchmarks() {
  const qc = useQueryClient();
  const [showForm, setShowForm] = useState(false);
  const [datasetId, setDatasetId] = useState("");
  const [evaluator, setEvaluator] = useState("exact_match");
  const [trials, setTrials] = useState("2");
  const [chosen, setChosen] = useState<string[]>([]);
  const [selectedRun, setSelectedRun] = useState<BenchRun | null>(null);

  const runs = usePagedQuery<BenchRun>(["bench-runs"], "/benchmarks/runs", 10);
  const { isLoading, refetch, isFetching } = runs;
  const { data: datasets } = useQuery<Dataset[]>({
    queryKey: ["datasets"],
    queryFn: () => apiList("/evaluations/datasets"),
  });
  const { data: models } = useQuery<Model[]>({ queryKey: ["models"], queryFn: () => apiList("/models") });
  const { data: results, isFetching: resultsLoading } = useQuery<BenchResult[]>({
    queryKey: ["bench-results", selectedRun?.id],
    queryFn: () => api(`/benchmarks/runs/${selectedRun?.id}/results`),
    enabled: !!selectedRun,
  });

  const effectiveDataset = datasetId || datasets?.[0]?.id || "";
  const effectiveChosen = chosen.length ? chosen : (models ?? []).slice(0, 3).map((m) => m.id);

  const toggleModel = (id: string) => {
    setChosen((prev) => {
      const base = prev.length ? prev : (models ?? []).slice(0, 3).map((m) => m.id);
      return base.includes(id) ? base.filter((value) => value !== id) : [...base, id];
    });
  };

  const runMutation = useMutation({
    mutationFn: async () => {
      const dataset = datasets?.find((d) => d.id === effectiveDataset);
      if (!dataset) throw new Error("Select a dataset before running a benchmark.");
      if (effectiveChosen.length === 0) throw new Error("Select at least one model.");
      const run = await api<BenchRun>("/benchmarks/runs", {
        method: "POST",
        body: JSON.stringify({
          name: `bench · ${dataset.name}`,
          dataset: dataset.name,
          config: {
            model_ids: effectiveChosen,
            evaluator,
            trials: Number(trials) || 1,
            seed: 7,
            temperature: 0,
          },
        }),
      });
      await api(`/benchmarks/runs/${run.id}/execute`, { method: "POST" });
      return run;
    },
    onSuccess: (run) => {
      qc.invalidateQueries({ queryKey: ["bench-runs"] });
      setSelectedRun(run);
      setShowForm(false);
    },
  });

  if (isLoading) return <PageSkeleton />;

  const runList = runs.data?.items ?? [];
  const resultList = results ?? [];
  const bestScore = resultList.length ? Math.max(...resultList.map((r) => r.score_mean)) : null;
  const modelName = (id: string) => models?.find((m) => m.id === id)?.name ?? shortId(id);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Quality"
        title="Benchmarks"
        description="Repeated trials across models on a pinned dataset, with per-model latency percentiles, cost and seeded confidence intervals."
        actions={
          <>
            <Button variant="secondary" onClick={() => refetch()}>
              <RefreshCw size={14} className={isFetching ? "animate-spin" : undefined} />
              Refresh
            </Button>
            <Button variant="accent" onClick={() => setShowForm((v) => !v)}>
              <Plus size={14} /> New benchmark
            </Button>
          </>
        }
      />

      {showForm && (
        <Card className="animate-fade-up p-5">
          <div className="flex items-start justify-between gap-4">
            <div>
              <h2 className="text-sm font-semibold text-ink-800">Configure benchmark</h2>
              <p className="mt-0.5 text-xs text-ink-400">
                Each model is evaluated over the same dataset hash and repeated trials.
              </p>
            </div>
            <Badge tone="neutral">{effectiveChosen.length} models selected</Badge>
          </div>

          <div className="mt-4 grid gap-3 md:grid-cols-3">
            <label className="space-y-1.5 md:col-span-2">
              <span className="text-xs font-semibold uppercase tracking-wider text-ink-400">Dataset</span>
              <select className="field" value={effectiveDataset} onChange={(e) => setDatasetId(e.target.value)}>
                {(datasets ?? []).map((ds) => (
                  <option key={ds.id} value={ds.id}>
                    {ds.name} · v{ds.version}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1.5">
              <span className="text-xs font-semibold uppercase tracking-wider text-ink-400">Evaluator</span>
              <select className="field" value={evaluator} onChange={(e) => setEvaluator(e.target.value)}>
                <option value="exact_match">exact_match</option>
                <option value="contains">contains</option>
                <option value="numeric">numeric</option>
                <option value="token_f1">token_f1</option>
                <option value="groundedness">groundedness</option>
                <option value="retrieval">retrieval</option>
                <option value="safety">safety</option>
                <option value="judge">judge (requires calibration)</option>
              </select>
            </label>
          </div>

          <div className="mt-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-ink-400">Models</span>
              <label className="flex items-center gap-2 text-xs text-ink-400">
                Trials
                <input
                  className="h-7 w-16 rounded-lg border border-line px-2 text-xs focus:border-accent-400 focus:outline-none"
                  value={trials}
                  onChange={(e) => setTrials(e.target.value)}
                  inputMode="numeric"
                />
              </label>
            </div>
            <div className="mt-2 grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
              {(models ?? []).map((model) => {
                const checked = effectiveChosen.includes(model.id);
                return (
                  <button
                    key={model.id}
                    onClick={() => toggleModel(model.id)}
                    className={cn(
                      "flex items-center gap-2.5 rounded-xl border px-3 py-2.5 text-left transition-colors",
                      checked ? "border-accent-200 bg-accent-50/50" : "border-line bg-white hover:bg-surface-subtle",
                    )}
                  >
                    <span
                      className={cn(
                        "grid h-4 w-4 shrink-0 place-items-center rounded border",
                        checked ? "border-accent-500 bg-accent-500 text-white" : "border-ink-200 bg-white",
                      )}
                    >
                      {checked && <Check size={10} />}
                    </span>
                    <span className="min-w-0">
                      <span className="block truncate text-xs font-medium text-ink-700">{model.name}</span>
                      <span className="block truncate text-xs text-ink-400">{model.provider}</span>
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

          {runMutation.isError && (
            <p className="mt-3 rounded-lg bg-danger-50 px-3 py-2 text-xs text-danger-700">{String(runMutation.error)}</p>
          )}
          <div className="mt-4 flex items-center gap-2">
            <Button variant="accent" onClick={() => runMutation.mutate()} loading={runMutation.isPending}>
              {!runMutation.isPending && <Play size={13} />}
              Create & execute
            </Button>
            <Button variant="ghost" onClick={() => setShowForm(false)}>
              Cancel
            </Button>
          </div>
        </Card>
      )}

      <Card className="overflow-hidden">
        <CardHeader
          title="Benchmark runs"
          description={`${runs.total} runs · dataset-hash pinned`}
          action={<Badge tone="neutral">nearest-rank percentiles</Badge>}
          className="pb-4"
        />
        <Table>
          <thead>
            <tr>
              <Th>Run</Th>
              <Th>Dataset</Th>
              <Th className="hidden xl:table-cell">Evaluator</Th>
              <Th className="text-right">Models</Th>
              <Th className="hidden text-right xl:table-cell">Trials</Th>
              <Th>Status</Th>
              <Th className="hidden lg:table-cell">Created</Th>
              <Th className="text-right">Action</Th>
            </tr>
          </thead>
          <tbody>
            {runList.map((run) => (
              <tr key={run.id} className="transition-colors hover:bg-surface-subtle/70">
                <Td>
                  <p className="max-w-[220px] truncate text-xs font-medium text-ink-800">{run.name}</p>
                  <p className="font-mono text-xs text-ink-400">{shortId(run.id)}</p>
                </Td>
                <Td className="max-w-[160px] truncate text-xs">{run.dataset}</Td>
                <Td className="hidden xl:table-cell">
                  <Badge tone="neutral">{run.config?.evaluator ?? "—"}</Badge>
                </Td>
                <Td className="tabular text-right text-xs">{run.config?.model_ids?.length ?? 0}</Td>
                <Td className="tabular hidden text-right text-xs xl:table-cell">{run.config?.trials ?? 1}</Td>
                <Td>
                  <StatusBadge status={run.status} />
                </Td>
                <Td className="hidden text-xs text-ink-400 lg:table-cell">{fmtDate(run.created_at)}</Td>
                <Td className="text-right">
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => setSelectedRun(run)}
                    className={selectedRun?.id === run.id ? "text-accent-700" : undefined}
                  >
                    <BarChart3 size={13} /> Results
                  </Button>
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
        {runList.length > 0 && (
          <Pagination
            page={runs.page}
            pageSize={runs.pageSize}
            total={runs.total}
            onPage={runs.setPage}
            label="runs"
          />
        )}
        {runList.length === 0 && (
          <div className="p-5">
            <EmptyState
              icon={BarChart3}
              title="No benchmark runs"
              description="Create a run to compare models on a pinned dataset with repeated trials."
              action={
                <Button variant="accent" size="sm" onClick={() => setShowForm(true)}>
                  <Plus size={13} /> New benchmark
                </Button>
              }
            />
          </div>
        )}
      </Card>

      {selectedRun && (
        <Card className="overflow-hidden">
          <CardHeader
            title="Results"
            description={`${selectedRun.name} · ${selectedRun.dataset}`}
            action={
              <div className="flex items-center gap-2">
                {resultsLoading && <RefreshCw size={13} className="animate-spin text-ink-400" />}
                <Badge tone={selectedRun.config?.provider_mode === "simulation" ? "warning" : "neutral"}>
                  {selectedRun.config?.provider_mode === "simulation" ? "simulation" : "live"}
                </Badge>
                <Link to={`/compare?run=${selectedRun.id}`} className={buttonClass("secondary", "sm")}>
                  <Scale size={13} /> Compare
                </Link>
              </div>
            }
            className="pb-4"
          />
          <Table>
            <thead>
              <tr>
                <Th>Model</Th>
                <Th className="text-right">Score</Th>
                <Th className="hidden whitespace-nowrap text-right xl:table-cell">95% CI</Th>
                <Th className="text-right">Accuracy</Th>
                <Th className="text-right">P50</Th>
                <Th className="text-right">P95</Th>
                <Th className="hidden text-right xl:table-cell">P99</Th>
                <Th className="hidden text-right xl:table-cell">Tokens</Th>
                <Th className="text-right">Cost</Th>
                <Th className="text-right">Errors</Th>
              </tr>
            </thead>
            <tbody>
              {resultList.map((result) => {
                const isBest = bestScore !== null && result.score_mean === bestScore;
                return (
                  <tr
                    key={result.id}
                    className={cn("transition-colors", isBest ? "bg-accent-50/40" : "hover:bg-surface-subtle/70")}
                  >
                    <Td>
                      <div className="flex items-center gap-2">
                        <span className="grid h-7 w-7 place-items-center rounded-lg bg-ink-100/70 text-ink-500">
                          <Cpu size={13} />
                        </span>
                        <div className="min-w-0">
                          <p className="truncate text-xs font-medium text-ink-800">{modelName(result.model_id)}</p>
                          <p className="font-mono text-xs text-ink-400">{shortId(result.model_id)}</p>
                        </div>
                        {isBest && (
                          <Badge tone="accent">
                            <Trophy size={10} /> Best
                          </Badge>
                        )}
                      </div>
                    </Td>
                    <Td className="tabular text-right text-xs font-semibold text-ink-900">{result.score_mean.toFixed(3)}</Td>
                    <Td className="tabular hidden whitespace-nowrap text-right text-xs text-ink-400 xl:table-cell">
                      {result.score_ci95_low.toFixed(2)} – {result.score_ci95_high.toFixed(2)}
                    </Td>
                    <Td className="tabular text-right text-xs">{fmtPct(result.accuracy)}</Td>
                    <Td className="tabular text-right text-xs">{fmtMs(result.latency_ms_p50)}</Td>
                    <Td className="tabular text-right text-xs">{fmtMs(result.latency_ms_p95)}</Td>
                    <Td className="tabular hidden text-right text-xs xl:table-cell">{fmtMs(result.latency_ms_p99)}</Td>
                    <Td className="tabular hidden text-right text-xs xl:table-cell">{fmtNumber(result.tokens_total)}</Td>
                    <Td className="tabular text-right text-xs">{fmtMoney(result.cost_usd, 6)}</Td>
                    <Td className={cn("tabular text-right text-xs", result.errors > 0 && "text-danger-600")}>
                      {result.errors}
                    </Td>
                  </tr>
                );
              })}
            </tbody>
          </Table>
          {resultList.length === 0 && !resultsLoading && (
            <p className="px-5 pb-5 text-xs text-ink-400">No results for this run yet.</p>
          )}
          <div className="border-t border-line px-5 py-3 text-xs text-ink-400">
            Percentiles are nearest-rank. Confidence intervals reflect sampling variation across items, not provider
            nondeterminism.
          </div>
        </Card>
      )}
    </div>
  );
}
