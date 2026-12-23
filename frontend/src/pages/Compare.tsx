import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { CircleCheck, Scale, TriangleAlert } from "lucide-react";
import { api, apiList } from "../lib/api";
import { MIN_QUESTIONS, buildRows, verdict, type BenchResult, type CompareRow } from "../lib/compare";
import { fmtDate, fmtMs, fmtNumber, fmtPct, shortId } from "../lib/format";
import { TradeoffChart, costLabel } from "../components/TradeoffChart";
import {
  Badge,
  Card,
  CardHeader,
  EmptyState,
  PageHeader,
  PageSkeleton,
  Skeleton,
  Table,
  Td,
  Th,
  buttonClass,
  cn,
} from "../components/ui";

type Run = {
  id: string;
  name: string;
  dataset: string;
  dataset_hash: string | null;
  status: string;
  config: { evaluator?: string; trials?: number };
  created_at: string;
};

type Model = { id: string; name: string };

const verdictTones = {
  success: "border-success-100 bg-success-50",
  warning: "border-warning-100 bg-warning-50",
  neutral: "border-line bg-white",
};

function Check({ ok, title, detail }: { ok: boolean; title: string; detail: string }) {
  const Icon = ok ? CircleCheck : TriangleAlert;
  return (
    <li className="flex gap-3">
      <Icon size={18} className={cn("mt-0.5 shrink-0", ok ? "text-success-600" : "text-warning-600")} aria-hidden />
      <div>
        <p className="text-sm font-medium text-ink-800">
          <span className="sr-only">{ok ? "Passed: " : "Warning: "}</span>
          {title}
        </p>
        <p className="mt-0.5 text-xs leading-relaxed text-ink-400">{detail}</p>
      </div>
    </li>
  );
}

function Interval({ row }: { row: CompareRow }) {
  return (
    <div className="flex items-center sm:min-w-[300px] gap-3">
      <span className="tabular w-12 text-right text-sm font-semibold text-ink-900">{fmtPct(row.score, 0)}</span>
      <div className="relative hidden h-4 flex-1 sm:block" aria-hidden>
        <div className="absolute inset-x-0 top-1/2 h-px bg-line" />
        <div
          className="absolute top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-accent-200"
          style={{ left: `${row.low * 100}%`, width: `${(row.high - row.low) * 100}%` }}
        />
        <div
          className={cn(
            "absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2",
            row.simulated ? "border-accent-600 bg-white" : "border-accent-600 bg-accent-600",
          )}
          style={{ left: `${row.score * 100}%` }}
        />
      </div>
      <span className="tabular w-24 whitespace-nowrap text-xs text-ink-400">
        {fmtPct(row.low, 0)} to {fmtPct(row.high, 0)}
      </span>
    </div>
  );
}

export default function Compare() {
  const [params, setParams] = useSearchParams();
  const { data: runs, isLoading } = useQuery<Run[]>({
    queryKey: ["bench-runs", "compare"],
    queryFn: () => apiList("/benchmarks/runs?limit=100"),
  });
  const { data: models } = useQuery<Model[]>({ queryKey: ["models"], queryFn: () => apiList("/models") });

  const completed = (runs ?? []).filter((run) => run.status === "completed");
  const run = completed.find((item) => item.id === params.get("run")) ?? completed[0];
  const { data: results, error } = useQuery<BenchResult[]>({
    queryKey: ["bench-results", run?.id],
    queryFn: () => api(`/benchmarks/runs/${run?.id}/results`),
    enabled: !!run,
  });

  if (isLoading) return <PageSkeleton />;

  const header = (
    <PageHeader
      eyebrow="Quality"
      title="Compare models"
      description="Is one model really better, and is it worth its price? One benchmark run, with the uncertainty shown."
      actions={
        run && (
          <label className="flex max-w-full items-center gap-2 text-sm text-ink-500">
            Run
            <select
              className="field w-64 max-w-full"
              value={run.id}
              onChange={(event) => setParams({ run: event.target.value })}
            >
              {completed.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name} · {fmtDate(item.created_at)}
                </option>
              ))}
            </select>
          </label>
        )
      }
    />
  );

  if (!run) {
    return (
      <div className="space-y-6">
        {header}
        <EmptyState
          icon={Scale}
          title="Nothing to compare yet"
          description="Run a benchmark with at least two models. Its scores, costs and intervals will appear here."
          action={
            <Link to="/benchmarks" className={buttonClass("accent", "sm")}>
              Open benchmarks
            </Link>
          }
        />
      </div>
    );
  }

  const rows = buildRows(results ?? [], (id) => models?.find((model) => model.id === id)?.name ?? shortId(id));
  const skipped = (results?.length ?? 0) - rows.length;
  const summary = verdict(rows);
  const simulated = rows.some((row) => row.simulated);
  const samples = Math.max(0, ...rows.map((row) => row.samples));
  const errors = (results ?? []).reduce((sum, result) => sum + result.errors, 0);

  return (
    <div className="space-y-6">
      {header}

      {error ? (
        <p role="alert" className="rounded-xl border border-danger-100 bg-danger-50 px-4 py-3 text-sm text-danger-700">
          {String(error)}
        </p>
      ) : !results ? (
        <Skeleton className="h-96 rounded-2xl" />
      ) : (
        <>
          <section className={cn("rounded-2xl border px-5 py-5 sm:px-6", verdictTones[summary.tone])}>
            <h2 className="text-xl font-semibold tracking-tight text-ink-900">{summary.title}</h2>
            <p className="mt-1 max-w-3xl text-sm leading-relaxed text-ink-600">{summary.detail}</p>
          </section>

          {rows.length > 0 && (
            <div className="grid gap-5 xl:grid-cols-12">
              <Card className="xl:col-span-8">
                <CardHeader
                  title="Score against cost"
                  description="Higher and further left is better. Vertical lines are 95% intervals."
                  action={<Badge tone={simulated ? "warning" : "success"}>{simulated ? "Simulated" : "Real answers"}</Badge>}
                />
                <div className="px-3 pb-4 pt-4 sm:px-5">
                  <TradeoffChart rows={rows} />
                </div>
              </Card>

              <Card className="p-5 xl:col-span-4">
                <h2 className="text-sm font-semibold text-ink-800">Can you trust this run?</h2>
                <ul className="mt-4 space-y-4">
                  <Check
                    ok={!simulated}
                    title={simulated ? "Answers are simulated" : "Answers come from real models"}
                    detail={simulated ? "Routing ignores these results." : "Every answer was returned by the provider."}
                  />
                  <Check
                    ok={samples >= MIN_QUESTIONS}
                    title={`${fmtNumber(samples)} ${samples === 1 ? "question" : "questions"}`}
                    detail={
                      samples >= MIN_QUESTIONS
                        ? "Intervals still only describe this dataset."
                        : `Aim for at least ${MIN_QUESTIONS}, as a rule of thumb. With fewer, intervals are unreliable.`
                    }
                  />
                  <Check
                    ok={errors === 0}
                    title={errors === 0 ? "No failed calls" : `${fmtNumber(errors)} failed calls`}
                    detail={errors === 0 ? "Every model answered every question." : "Failed calls are left out of the scores."}
                  />
                  <Check
                    ok={!!run.dataset_hash}
                    title="Same questions for every model"
                    detail={`Dataset ${run.dataset}, version ${shortId(run.dataset_hash)}, scored with ${run.config.evaluator ?? "the default evaluator"}.`}
                  />
                </ul>
              </Card>
            </div>
          )}

          {rows.length > 0 && (
            <Card className="overflow-hidden">
              <CardHeader title="All models" description="Best score first" className="pb-4" />
              <Table>
                <thead>
                  <tr>
                    <Th>Model</Th>
                    <Th>Score and 95% interval</Th>
                    <Th className="text-right">Cost per 1,000</Th>
                    <Th className="text-right">Median latency</Th>
                    <Th className="text-right">P95 latency</Th>
                    <Th className="text-right">Failed calls</Th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => (
                    <tr key={row.id}>
                      <Td className="whitespace-nowrap font-medium text-ink-800">{row.name}</Td>
                      <Td>
                        <Interval row={row} />
                      </Td>
                      <Td className="tabular text-right">{costLabel(row.costPer1k)}</Td>
                      <Td className="tabular text-right">{fmtMs(row.p50)}</Td>
                      <Td className="tabular text-right">{fmtMs(row.p95)}</Td>
                      <Td className="tabular text-right">{row.errors}</Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
              {skipped > 0 && (
                <p className="px-5 py-3 text-xs text-ink-400">
                  {skipped} {skipped === 1 ? "model is" : "models are"} not shown because no call succeeded.
                </p>
              )}
            </Card>
          )}
        </>
      )}
    </div>
  );
}
