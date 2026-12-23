import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  ArrowUpRight,
  ChevronRight,
  Database,
  FlaskConical,
  Play,
  Plus,
  RefreshCw,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { api, apiList } from "../lib/api";
import { fmtDate, fmtMoney, fmtNumber, fmtPct, shortId } from "../lib/format";
import { usePagedQuery } from "../lib/pagination";
import { Pagination } from "../components/Pagination";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  Drawer,
  EmptyState,
  PageHeader,
  PageSkeleton,
  StatusBadge,
  Table,
  Td,
  Th,
  cn,
} from "../components/ui";

type Dataset = {
  id: string;
  name: string;
  description: string | null;
  kind: string;
  version: number;
  content_hash: string | null;
  created_at: string;
};

type EvalRun = {
  id: string;
  dataset_id: string;
  model_id: string | null;
  status: string;
  metrics: Record<string, any>;
  config: Record<string, any>;
  created_at: string;
  completed_at: string | null;
};

type EvalResult = {
  id: string;
  item_id: string;
  score: number;
  passed: boolean;
  error: string | null;
  details: Record<string, unknown>;
};

type Model = { id: string; name: string };

type Evaluator = {
  id: string;
  name: string;
  kind: string;
  description: string | null;
  created_at: string;
};

type EvaluatorVersion = {
  id: string;
  evaluator_id: string;
  version: number;
  config: Record<string, unknown>;
  code_hash: string | null;
  calibration: Calibration | Record<string, never>;
  created_at: string;
};

type Calibration = {
  calibrated: boolean;
  agreement: number;
  precision: number;
  recall: number;
  f1: number;
  scored: number;
  samples: number;
  skipped: number;
  errors: number;
  min_samples: number;
  threshold: number;
  confusion?: Record<string, number>;
  calibrated_at?: string;
};

const evaluators = [
  { value: "contains", label: "contains — reference as whole words" },
  { value: "numeric", label: "numeric — last number equals reference" },
  { value: "exact_match", label: "exact_match — normalized equality" },
  { value: "token_f1", label: "token_f1 — token overlap" },
  { value: "judge", label: "judge — calibrated LLM judge" },
  { value: "groundedness", label: "groundedness — context token support" },
  { value: "retrieval", label: "retrieval — set precision/recall/F1" },
  { value: "safety", label: "safety — secret / PII heuristics" },
];

function hasCalibration(value: Calibration | Record<string, never>): value is Calibration {
  return typeof (value as Calibration).calibrated === "boolean";
}

export default function Evaluations() {
  const qc = useQueryClient();
  const [showForm, setShowForm] = useState(false);
  const [datasetId, setDatasetId] = useState("");
  const [modelId, setModelId] = useState("");
  const [evaluator, setEvaluator] = useState("contains");
  const [seed, setSeed] = useState("42");
  const [temperature, setTemperature] = useState("0");
  const [selected, setSelected] = useState<EvalRun | null>(null);
  const [calEvaluatorId, setCalEvaluatorId] = useState("");
  const [calVersionId, setCalVersionId] = useState("");
  const [calDatasetId, setCalDatasetId] = useState("");
  const [calMinSamples, setCalMinSamples] = useState("10");

  const { data: datasets, isLoading, refetch, isFetching } = useQuery<Dataset[]>({
    queryKey: ["datasets"],
    queryFn: () => apiList("/evaluations/datasets"),
  });
  const runs = usePagedQuery<EvalRun>(["eval-runs"], "/evaluations/runs", 10);
  const { data: models } = useQuery<Model[]>({ queryKey: ["models"], queryFn: () => apiList("/models") });
  const { data: results } = useQuery<EvalResult[]>({
    queryKey: ["eval-results", selected?.id],
    queryFn: () => apiList(`/evaluations/runs/${selected?.id}/results`),
    enabled: !!selected,
  });
  const { data: evaluatorList } = useQuery<Evaluator[]>({
    queryKey: ["evaluators"],
    queryFn: () => apiList("/evaluations/evaluators"),
  });

  const judgeEvaluators = (evaluatorList ?? []).filter((item) => item.kind === "judge");
  const activeCalEvaluatorId = calEvaluatorId || judgeEvaluators[0]?.id || "";

  const { data: calVersions } = useQuery<EvaluatorVersion[]>({
    queryKey: ["evaluator-versions", activeCalEvaluatorId],
    queryFn: () => apiList(`/evaluations/evaluators/${activeCalEvaluatorId}/versions`),
    enabled: !!activeCalEvaluatorId,
  });
  const activeCalVersionId = calVersionId || calVersions?.[0]?.id || "";
  const activeCalVersion = calVersions?.find((version) => version.id === activeCalVersionId);
  const calibration =
    activeCalVersion && hasCalibration(activeCalVersion.calibration)
      ? activeCalVersion.calibration
      : null;

  const calibrateMutation = useMutation({
    mutationFn: async () => {
      const dataset = calDatasetId || datasets?.[0]?.id;
      if (!dataset) throw new Error("No dataset available. Create a calibration dataset first.");
      if (!activeCalEvaluatorId || !activeCalVersionId) {
        throw new Error("Register a judge evaluator and version before calibrating.");
      }
      const minSamples = Number(calMinSamples);
      return api<Calibration>(
        `/evaluations/evaluators/${activeCalEvaluatorId}/versions/${activeCalVersionId}/calibrate`,
        {
          method: "POST",
          body: JSON.stringify({
            dataset_id: dataset,
            min_samples: Number.isFinite(minSamples) && minSamples > 0 ? minSamples : undefined,
          }),
        },
      );
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["evaluator-versions"] });
      qc.invalidateQueries({ queryKey: ["evaluators"] });
    },
  });

  const runMutation = useMutation({
    mutationFn: async () => {
      const ds = datasetId || datasets?.[0]?.id;
      if (!ds) throw new Error("No dataset available. Create a dataset first.");
      const run = await api<EvalRun>("/evaluations/runs", {
        method: "POST",
        body: JSON.stringify({
          dataset_id: ds,
          model_id: modelId || null,
          evaluator,
          seed: Number(seed) || 0,
          temperature: Number(temperature) || 0,
        }),
      });
      return api<EvalRun>(`/evaluations/runs/${run.id}/execute`, { method: "POST" });
    },
    onSuccess: (executed) => {
      qc.invalidateQueries({ queryKey: ["eval-runs"] });
      qc.invalidateQueries({ queryKey: ["datasets"] });
      setShowForm(false);
      setSelected(executed);
    },
  });

  if (isLoading) return <PageSkeleton />;

  const datasetList = datasets ?? [];
  const runList = runs.data?.items ?? [];
  const effectiveDataset = datasetId || datasetList[0]?.id || "";
  const selectedDataset = datasetList.find((d) => d.id === effectiveDataset);

  const datasetName = (id: string) => datasetList.find((d) => d.id === id)?.name ?? shortId(id);

  const metric = (run: EvalRun, key: string): number | null => {
    const value = run.metrics?.[key];
    return typeof value === "number" ? value : null;
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Quality"
        title="Evaluations"
        description="Versioned datasets, calibrated evaluators and reproducible runs with seeded confidence intervals."
        actions={
          <>
            <Button variant="secondary" onClick={() => refetch()}>
              <RefreshCw size={14} className={isFetching ? "animate-spin" : undefined} />
              Refresh
            </Button>
            <Button variant="accent" onClick={() => setShowForm((v) => !v)}>
              <Plus size={14} /> New run
            </Button>
          </>
        }
      />

      {showForm && (
        <Card className="animate-fade-up p-5">
          <div className="flex items-start justify-between gap-4">
            <div>
              <h2 className="text-sm font-semibold text-ink-800">Run an evaluation</h2>
              <p className="mt-0.5 text-xs text-ink-400">
                The dataset hash is pinned at creation; runs fail if the dataset changes afterwards.
              </p>
            </div>
            <Badge tone="neutral">{datasetList.length} datasets</Badge>
          </div>
          <div className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-5">
            <label className="space-y-1.5 xl:col-span-2">
              <span className="text-[10px] font-semibold uppercase tracking-wider text-ink-300">Dataset</span>
              <select className="field" value={effectiveDataset} onChange={(e) => setDatasetId(e.target.value)}>
                {datasetList.map((ds) => (
                  <option key={ds.id} value={ds.id}>
                    {ds.name} · v{ds.version}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1.5">
              <span className="text-[10px] font-semibold uppercase tracking-wider text-ink-300">Model</span>
              <select className="field" value={modelId} onChange={(e) => setModelId(e.target.value)}>
                <option value="">Default provider</option>
                {(models ?? []).map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1.5">
              <span className="text-[10px] font-semibold uppercase tracking-wider text-ink-300">Evaluator</span>
              <select className="field" value={evaluator} onChange={(e) => setEvaluator(e.target.value)}>
                {evaluators.map((ev) => (
                  <option key={ev.value} value={ev.value}>
                    {ev.label}
                  </option>
                ))}
              </select>
            </label>
            <div className="grid grid-cols-2 gap-3">
              <label className="space-y-1.5">
                <span className="text-[10px] font-semibold uppercase tracking-wider text-ink-300">Seed</span>
                <input className="field" value={seed} onChange={(e) => setSeed(e.target.value)} inputMode="numeric" />
              </label>
              <label className="space-y-1.5">
                <span className="text-[10px] font-semibold uppercase tracking-wider text-ink-300">Temp.</span>
                <input
                  className="field"
                  value={temperature}
                  onChange={(e) => setTemperature(e.target.value)}
                  inputMode="decimal"
                />
              </label>
            </div>
          </div>
          {selectedDataset && (
            <p className="mt-3 text-[11px] text-ink-400">
              Pinned content hash{" "}
              <code className="font-mono text-[10px] text-ink-500">
                {selectedDataset.content_hash ? selectedDataset.content_hash.slice(0, 16) : "not hashed yet"}
              </code>
            </p>
          )}
          {runMutation.isError && (
            <p className="mt-3 rounded-lg bg-danger-50 px-3 py-2 text-[11px] text-danger-700">{String(runMutation.error)}</p>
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

      <div>
        <div className="mb-3 flex items-end justify-between">
          <div>
            <h2 className="text-sm font-semibold text-ink-800">Datasets</h2>
            <p className="mt-0.5 text-xs text-ink-400">
              Showing {Math.min(6, datasetList.length)} of {datasetList.length} · newest first
            </p>
          </div>
        </div>
        {datasetList.length === 0 ? (
          <EmptyState
            icon={Database}
            title="No datasets"
            description="Create a dataset and add items through the evaluation API before running an evaluation."
          />
        ) : (
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {datasetList.slice(0, 6).map((dataset) => (
              <Card
                key={dataset.id}
                className={cn(
                  "cursor-pointer p-4 transition-shadow hover:shadow-lift",
                  dataset.id === effectiveDataset && "ring-2 ring-accent-200",
                )}
                onClick={() => {
                  setDatasetId(dataset.id);
                  setShowForm(true);
                  window.scrollTo({ top: 0, behavior: "smooth" });
                }}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate text-xs font-semibold text-ink-800">{dataset.name}</p>
                    <p className="mt-0.5 truncate text-[11px] text-ink-400">{dataset.description || "No description"}</p>
                  </div>
                  <Badge tone="accent">v{dataset.version}</Badge>
                </div>
                <div className="mt-3 flex items-center justify-between text-[10px] text-ink-300">
                  <span className="flex items-center gap-1">
                    <Database size={11} /> {dataset.kind}
                  </span>
                  <span>{fmtDate(dataset.created_at)}</span>
                </div>
                <p className="mt-2 truncate font-mono text-[9px] text-ink-300">
                  {dataset.content_hash ? dataset.content_hash.slice(0, 32) : "unhashed"}
                </p>
              </Card>
            ))}
          </div>
        )}
      </div>

      <Card className="p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-accent-50 text-accent-600">
              <ShieldCheck size={17} />
            </span>
            <div>
              <h2 className="text-sm font-semibold text-ink-800">Judge calibration</h2>
              <p className="mt-0.5 max-w-2xl text-xs text-ink-400">
                Judge scores stay untrusted until a version is calibrated against labelled items.
                Each calibration item needs <code>input.answer</code>, <code>expected.answer</code>{" "}
                and <code>expected.label</code> (0 or 1).
              </p>
            </div>
          </div>
          {calibration && (
            <Badge tone={calibration.calibrated ? "success" : "warning"} dot>
              {calibration.calibrated ? "Calibrated" : "Not calibrated"}
            </Badge>
          )}
        </div>

        {judgeEvaluators.length === 0 ? (
          <p className="mt-4 rounded-xl border border-dashed border-line bg-surface-subtle/60 px-4 py-3 text-[11px] text-ink-400">
            No judge evaluator is registered yet. Execute a judge run or register an evaluator with
            kind <code>judge</code> first.
          </p>
        ) : (
          <>
            <div className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-4">
              <label className="space-y-1.5">
                <span className="text-[10px] font-semibold uppercase tracking-wider text-ink-300">
                  Judge evaluator
                </span>
                <select
                  className="field"
                  value={activeCalEvaluatorId}
                  onChange={(e) => {
                    setCalEvaluatorId(e.target.value);
                    setCalVersionId("");
                  }}
                >
                  {judgeEvaluators.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="space-y-1.5">
                <span className="text-[10px] font-semibold uppercase tracking-wider text-ink-300">
                  Version
                </span>
                <select
                  className="field"
                  value={activeCalVersionId}
                  onChange={(e) => setCalVersionId(e.target.value)}
                >
                  {(calVersions ?? []).map((version) => (
                    <option key={version.id} value={version.id}>
                      v{version.version}
                    </option>
                  ))}
                </select>
              </label>
              <label className="space-y-1.5">
                <span className="text-[10px] font-semibold uppercase tracking-wider text-ink-300">
                  Calibration dataset
                </span>
                <select
                  className="field"
                  value={calDatasetId || datasetList[0]?.id || ""}
                  onChange={(e) => setCalDatasetId(e.target.value)}
                >
                  {datasetList.map((dataset) => (
                    <option key={dataset.id} value={dataset.id}>
                      {dataset.name} · v{dataset.version}
                    </option>
                  ))}
                </select>
              </label>
              <label className="space-y-1.5">
                <span className="text-[10px] font-semibold uppercase tracking-wider text-ink-300">
                  Min labelled samples
                </span>
                <input
                  className="field"
                  value={calMinSamples}
                  onChange={(e) => setCalMinSamples(e.target.value)}
                  inputMode="numeric"
                />
              </label>
            </div>

            {calibration && (
              <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-6">
                {[
                  { label: "Agreement", value: fmtPct(calibration.agreement) },
                  { label: "Precision", value: fmtPct(calibration.precision) },
                  { label: "Recall", value: fmtPct(calibration.recall) },
                  { label: "F1", value: fmtPct(calibration.f1) },
                  { label: "Scored", value: `${calibration.scored}/${calibration.samples}` },
                  { label: "Errors", value: fmtNumber(calibration.errors) },
                ].map((item) => (
                  <div
                    key={item.label}
                    className="rounded-lg border border-line/70 bg-surface-subtle/50 px-2.5 py-2"
                  >
                    <p className="text-[9px] font-semibold uppercase tracking-[0.12em] text-ink-300">
                      {item.label}
                    </p>
                    <p className="tabular mt-0.5 text-xs font-semibold text-ink-700">{item.value}</p>
                  </div>
                ))}
              </div>
            )}

            {calibrateMutation.isError && (
              <p className="mt-3 rounded-lg bg-danger-50 px-3 py-2 text-[11px] text-danger-700">
                {String(calibrateMutation.error)}
              </p>
            )}

            <div className="mt-4 flex flex-wrap items-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                onClick={() => calibrateMutation.mutate()}
                loading={calibrateMutation.isPending}
              >
                {!calibrateMutation.isPending && <ShieldCheck size={13} />}
                Calibrate version
              </Button>
              <span className="text-[11px] text-ink-300">
                Calibration persists on the evaluator version; runs fail until it passes.
              </span>
            </div>
          </>
        )}
      </Card>

      <Card className="overflow-hidden">
        <CardHeader
          title="Runs"
          description={`${runs.total} evaluation runs`}
          action={<Badge tone="neutral">seeded bootstrap · 1000 resamples</Badge>}
          className="pb-4"
        />
        <Table>
          <thead>
            <tr>
              <Th>Run</Th>
              <Th className="hidden lg:table-cell">Dataset</Th>
              <Th>Evaluator</Th>
              <Th>Status</Th>
              <Th className="text-right">Score</Th>
              <Th className="text-right">Accuracy</Th>
              <Th className="whitespace-nowrap text-right">95% CI</Th>
              <Th className="hidden text-right xl:table-cell">Samples</Th>
              <Th className="hidden xl:table-cell">Created</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {runList.map((run) => {
              const low = metric(run, "score_ci95_low");
              const high = metric(run, "score_ci95_high");
              return (
                <tr
                  key={run.id}
                  onClick={() => setSelected(run)}
                  className="group cursor-pointer transition-colors hover:bg-surface-subtle/70"
                >
                  <Td>
                    <span className="font-mono text-[11px] text-ink-500">{shortId(run.id)}</span>
                  </Td>
                  <Td className="hidden max-w-[160px] truncate text-xs lg:table-cell">{datasetName(run.dataset_id)}</Td>
                  <Td>
                    <Badge tone="neutral">{run.config?.evaluator ?? "—"}</Badge>
                  </Td>
                  <Td>
                    <StatusBadge status={run.status} />
                  </Td>
                  <Td className="tabular text-right text-xs font-medium text-ink-800">
                    {metric(run, "score_mean")?.toFixed(3) ?? "—"}
                  </Td>
                  <Td className="tabular text-right text-xs">{fmtPct(metric(run, "accuracy"))}</Td>
                  <Td className="tabular whitespace-nowrap text-right text-[11px] text-ink-400">
                    {low !== null && high !== null ? `${low.toFixed(2)} – ${high.toFixed(2)}` : "—"}
                  </Td>
                  <Td className="tabular hidden text-right text-xs xl:table-cell">
                    {fmtNumber(metric(run, "samples"))}
                  </Td>
                  <Td className="hidden text-xs text-ink-400 xl:table-cell">{fmtDate(run.created_at)}</Td>
                  <Td className="w-10">
                    <ChevronRight size={15} className="text-ink-200 transition-colors group-hover:text-ink-400" />
                  </Td>
                </tr>
              );
            })}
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
              icon={FlaskConical}
              title="No evaluation runs"
              description="Pick a dataset and evaluator to create your first reproducible run."
              action={
                <Button variant="accent" size="sm" onClick={() => setShowForm(true)}>
                  <Plus size={13} /> New run
                </Button>
              }
            />
          </div>
        )}
      </Card>

      <Drawer
        open={!!selected}
        onClose={() => setSelected(null)}
        title="Evaluation run"
        subtitle={selected ? <span className="font-mono">{selected.id}</span> : null}
        badge={selected ? <StatusBadge status={selected.status} /> : null}
      >
        {selected && (
          <div className="space-y-5">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {[
                { label: "Score mean", value: metric(selected, "score_mean")?.toFixed(3) ?? "—" },
                { label: "Accuracy", value: fmtPct(metric(selected, "accuracy")) },
                { label: "Coverage", value: fmtPct(metric(selected, "coverage")) },
                { label: "Error rate", value: fmtPct(metric(selected, "error_rate")) },
                { label: "Samples", value: fmtNumber(metric(selected, "samples")) },
                { label: "Tokens", value: fmtNumber(metric(selected, "total_tokens")) },
                { label: "Cost", value: fmtMoney(metric(selected, "total_cost_usd"), 6) },
                {
                  label: "95% CI",
                  value:
                    metric(selected, "score_ci95_low") !== null && metric(selected, "score_ci95_high") !== null
                      ? `${metric(selected, "score_ci95_low")!.toFixed(2)} – ${metric(selected, "score_ci95_high")!.toFixed(2)}`
                      : "—",
                },
              ].map((item) => (
                <div key={item.label} className="rounded-xl border border-line/70 bg-white px-3 py-2.5">
                  <p className="text-[9px] font-semibold uppercase tracking-[0.12em] text-ink-300">{item.label}</p>
                  <p className="tabular mt-1 text-sm font-semibold text-ink-800">{item.value}</p>
                </div>
              ))}
            </div>

            {selected.metrics?.error && (
              <div className="rounded-xl border border-danger-100 bg-danger-50 px-3.5 py-3 text-[11px] leading-relaxed text-danger-700">
                {selected.metrics.error}
              </div>
            )}

            {selected.metrics?.evaluator === "judge" &&
              selected.metrics?.evaluator_calibration?.calibrated && (
                <div className="flex items-center justify-between rounded-xl border border-success-100 bg-success-50 px-3.5 py-2.5 text-[11px] text-success-700">
                  <span className="flex items-center gap-2">
                    <ShieldCheck size={14} /> Judge version calibrated
                  </span>
                  <span className="tabular">
                    agreement {fmtPct(selected.metrics.evaluator_calibration.agreement)} · F1{" "}
                    {fmtPct(selected.metrics.evaluator_calibration.f1)}
                  </span>
                </div>
              )}

            {selected.metrics?.limitations && (
              <div className="flex gap-2 rounded-xl border border-warning-100 bg-warning-50 px-3.5 py-3 text-[11px] leading-relaxed text-warning-700">
                <Sparkles size={14} className="mt-0.5 shrink-0" />
                {selected.metrics.limitations}
              </div>
            )}

            <Card className="overflow-hidden">
              <CardHeader
                title="Per-item results"
                description={`${results?.length ?? 0} scored items`}
                action={<Badge tone="neutral">{selected.config?.evaluator ?? "evaluator"}</Badge>}
                className="pb-3"
              />
              <Table className="min-w-[480px]">
                <thead>
                  <tr>
                    <Th>Item</Th>
                    <Th className="text-right">Score</Th>
                    <Th>Outcome</Th>
                    <Th>Error</Th>
                  </tr>
                </thead>
                <tbody>
                  {(results ?? []).map((result) => (
                    <tr key={result.id}>
                      <Td className="font-mono text-[11px] text-ink-500">{shortId(result.item_id)}</Td>
                      <Td className="tabular text-right text-xs">{result.score.toFixed(3)}</Td>
                      <Td>
                        <Badge tone={result.passed ? "success" : "danger"} dot>
                          {result.passed ? "Passed" : "Failed"}
                        </Badge>
                      </Td>
                      <Td className="text-[11px] text-ink-400">{result.error ?? "—"}</Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
              {(results ?? []).length === 0 && (
                <p className="px-5 pb-5 text-[11px] text-ink-300">No per-item results recorded.</p>
              )}
            </Card>

            <details className="rounded-xl border border-line bg-white">
              <summary className="cursor-pointer list-none px-4 py-3 text-xs font-medium text-ink-500 hover:text-ink-800">
                Run configuration
              </summary>
              <pre className="max-h-64 overflow-auto border-t border-line bg-surface-subtle p-4 text-[10px] leading-relaxed text-ink-500">
                {JSON.stringify({ config: selected.config, metrics: selected.metrics }, null, 2)}
              </pre>
            </details>

            <div className="flex items-center justify-between rounded-xl border border-line bg-white px-3.5 py-2.5 text-[11px] text-ink-400">
              <span>Dataset</span>
              <span className="flex items-center gap-1 font-medium text-ink-600">
                {datasetName(selected.dataset_id)} <ArrowUpRight size={12} />
              </span>
            </div>
          </div>
        )}
      </Drawer>
    </div>
  );
}
