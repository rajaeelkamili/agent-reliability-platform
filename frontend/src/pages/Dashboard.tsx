import type { ReactNode } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { Activity, ArrowDown, ArrowRight, ArrowUp, CircleCheck, TriangleAlert } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, apiList } from "../lib/api";
import { fmtMoney, fmtMs, fmtNumber, fmtPct } from "../lib/format";
import {
  FAILURE_ALERT,
  attentionItems,
  change,
  periodLabels,
  type BudgetStatus,
  type Change,
  type Overview,
  type Period,
  type SLOStatus,
} from "../lib/overview";
import {
  Card,
  CardHeader,
  ChartTooltip,
  EmptyState,
  PageHeader,
  PageSkeleton,
  ProgressBar,
  Segmented,
  buttonClass,
  cn,
  humanize,
} from "../components/ui";

const COMPLETED = "#6c5cf7";
const FAILED = "#e11d48";
const axis = { axisLine: false, tickLine: false, tick: { fontSize: 12, fill: "#5d6b85" } } as const;
const MAX_ITEMS = 4;

function Metric({
  label,
  value,
  delta,
  good,
  period,
}: {
  label: string;
  value: ReactNode;
  delta: Change | null;
  good?: "up" | "down";
  period: Period;
}) {
  const Arrow = delta?.direction === "up" ? ArrowUp : ArrowDown;
  const tone =
    !delta || delta.direction === "flat" || !good
      ? "text-ink-500"
      : delta.direction === good
        ? "text-success-700"
        : "text-danger-700";
  return (
    <div className="card p-4 sm:p-5">
      <p className="text-sm text-ink-500">{label}</p>
      <p className="tabular mt-1 text-2xl font-semibold tracking-tight text-ink-900 sm:text-[28px]">{value}</p>
      <p className="mt-1.5 text-xs text-ink-400">
        {delta ? (
          <>
            <span className={cn("whitespace-nowrap font-medium", tone)}>
              {delta.direction !== "flat" && <Arrow size={12} className="mb-0.5 mr-0.5 inline" aria-label={delta.direction === "up" ? "Up" : "Down"} />}
              {delta.text}
            </span>{" "}
            vs previous {periodLabels[period]}
          </>
        ) : (
          "No earlier data to compare"
        )}
      </p>
    </div>
  );
}

function Legend({ items }: { items: [string, string][] }) {
  return (
    <div className="flex gap-4 text-xs text-ink-500">
      {items.map(([label, color]) => (
        <span key={label} className="flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm" style={{ background: color }} />
          {label}
        </span>
      ))}
    </div>
  );
}

export default function Dashboard() {
  const [params, setParams] = useSearchParams();
  const requested = params.get("period");
  const period: Period = requested && requested in periodLabels ? (requested as Period) : "24h";

  const { data, error } = useQuery<Overview>({
    queryKey: ["overview", period],
    queryFn: () => api(`/analytics/overview?window=${period}`),
    placeholderData: keepPreviousData,
    refetchInterval: 60_000,
  });
  const { data: slos = [] } = useQuery<SLOStatus[]>({
    queryKey: ["slo-status"],
    queryFn: () => apiList("/slos/status"),
  });
  const { data: budgets = [] } = useQuery<BudgetStatus[]>({
    queryKey: ["budget-status"],
    queryFn: () => apiList("/budgets/status"),
  });

  const header = (
    <PageHeader
      eyebrow="Overview"
      title="Reliability overview"
      description="What needs attention, and how your agents are doing."
      actions={
        <Segmented
          label="Period"
          value={period}
          onChange={(value) => setParams({ period: value }, { replace: true })}
          options={[
            { value: "24h", label: "24 hours" },
            { value: "7d", label: "7 days" },
            { value: "30d", label: "30 days" },
          ]}
        />
      }
    />
  );

  if (error && !data) {
    return (
      <div className="space-y-6">
        {header}
        <p role="alert" className="rounded-xl border border-danger-100 bg-danger-50 px-4 py-3 text-sm text-danger-700">
          The overview could not be loaded: {error.message}
        </p>
      </div>
    );
  }
  if (!data) return <PageSkeleton />;

  const { current, previous } = data;
  const items = attentionItems(data, slos, budgets, period);
  const series = data.series.map((bucket) => ({
    ...bucket,
    label: new Date(bucket.start).toLocaleString(
      undefined,
      period === "24h" ? { hour: "2-digit", minute: "2-digit" } : { month: "short", day: "numeric" },
    ),
  }));
  const topSpend = Math.max(...data.models.map((model) => model.cost_usd), 0);
  const failures = Object.entries(data.failure_counts);

  return (
    <div className="space-y-6">
      {header}

      <section aria-labelledby="attention-title" className="card overflow-hidden">
        <div className="flex items-center gap-3 px-5 py-5 sm:px-6">
          {items.length > 0 ? (
            <TriangleAlert size={22} className="shrink-0 text-danger-600" aria-hidden />
          ) : (
            <CircleCheck size={22} className="shrink-0 text-success-600" aria-hidden />
          )}
          <h2 id="attention-title" className="text-xl font-semibold tracking-tight text-ink-900">
            {items.length > 0
              ? `${items.length} ${items.length === 1 ? "thing needs" : "things need"} attention`
              : current.traces > 0
                ? `Nothing needs attention in the last ${periodLabels[period]}`
                : `No runs in the last ${periodLabels[period]}`}
          </h2>
        </div>
        {items.length > 0 && (
          <ul className="border-t border-line">
            {items.slice(0, MAX_ITEMS).map((item) => (
              <li key={item.id} className="border-b border-line/70 last:border-b-0">
                <Link
                  to={item.to}
                  className="focus-ring group flex flex-col gap-2 px-5 py-3.5 transition-colors hover:bg-surface-subtle sm:flex-row sm:items-center sm:gap-4 sm:px-6"
                >
                  <span
                    className={cn("hidden h-2 w-2 shrink-0 rounded-full sm:block", item.tone === "danger" ? "bg-danger-500" : "bg-warning-500")}
                  />
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm font-medium text-ink-900">{item.title}</span>
                    <span className="mt-0.5 block text-sm text-ink-500">{item.detail}</span>
                  </span>
                  <span className="inline-flex shrink-0 items-center gap-1 text-sm font-medium text-accent-700">
                    {item.action}
                    <ArrowRight size={14} className="transition-transform group-hover:translate-x-0.5" aria-hidden />
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
        <p className="border-t border-line px-5 py-3 text-xs text-ink-400 sm:px-6">
          Shows missed objectives, budgets near their limit, and agents with {fmtPct(FAILURE_ALERT, 0)} or more failed runs.
        </p>
        {items.length > MAX_ITEMS && (
          <Link to="/failures" className="focus-ring block border-t border-line px-6 py-3 text-sm font-medium text-accent-700">
            See {items.length - MAX_ITEMS} more in Failures and Governance
          </Link>
        )}
      </section>

      {current.traces === 0 ? (
        <EmptyState
          icon={Activity}
          title="No agent runs in this period"
          description="Choose a longer period, or send runs with the Python SDK, REST or OpenTelemetry."
          action={
            <Link to="/traces" className={buttonClass("secondary", "sm")}>
              Open traces
            </Link>
          }
        />
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
            <Metric label="Success rate" value={fmtPct(current.success_rate)} delta={change(current.success_rate, previous.success_rate, "points")} good="up" period={period} />
            <Metric label="P95 duration" value={fmtMs(current.latency_p95_ms)} delta={change(current.latency_p95_ms, previous.latency_p95_ms, "percent")} good="down" period={period} />
            <Metric label="Runs" value={fmtNumber(current.traces)} delta={change(current.traces, previous.traces, "percent")} period={period} />
            <Metric label="Spend" value={fmtMoney(current.cost_usd, 2)} delta={change(current.cost_usd, previous.cost_usd, "percent")} period={period} />
          </div>

          <div className="grid gap-5 xl:grid-cols-2">
            <Card>
              <CardHeader
                title="Runs over time"
                description={data.bucket_hours === 24 ? "Per day" : `Per ${data.bucket_hours === 1 ? "hour" : `${data.bucket_hours} hours`}`}
                action={<Legend items={[["Completed", COMPLETED], ["Failed", FAILED]]} />}
              />
              <div
                role="img"
                aria-label={`${current.completed} completed and ${current.failed} failed runs in the last ${periodLabels[period]}`}
                className="h-60 px-2 pb-3 pt-4"
              >
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={series} margin={{ left: 0, right: 28, top: 4, bottom: 0 }} barCategoryGap="20%">
                    <CartesianGrid vertical={false} stroke="#eef0f6" />
                    <XAxis dataKey="label" minTickGap={36} {...axis} />
                    <YAxis allowDecimals={false} width={36} {...axis} />
                    <Tooltip content={<ChartTooltip />} cursor={{ fill: "#f6f7fb" }} />
                    <Bar dataKey="completed" name="Completed" stackId="runs" fill={COMPLETED} maxBarSize={22} stroke="#fff" />
                    <Bar dataKey="failed" name="Failed" stackId="runs" fill={FAILED} maxBarSize={22} stroke="#fff" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>

            <Card>
              <CardHeader title="P95 duration over time" description="95% of runs finished faster than this. Gaps mean no finished run." />
              <div
                role="img"
                aria-label={`P95 run duration is ${fmtMs(current.latency_p95_ms)} over the last ${periodLabels[period]}`}
                className="h-60 px-2 pb-3 pt-4"
              >
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={series} margin={{ left: 0, right: 28, top: 4, bottom: 0 }}>
                    <CartesianGrid vertical={false} stroke="#eef0f6" />
                    <XAxis dataKey="label" minTickGap={36} {...axis} />
                    <YAxis width={56} tickFormatter={(value: number) => (value >= 1000 ? `${value / 1000} s` : `${value} ms`)} {...axis} />
                    <Tooltip content={<ChartTooltip format={fmtMs} />} />
                    <Line type="linear" dataKey="latency_p95_ms" name="P95 duration" stroke={COMPLETED} strokeWidth={2} dot={{ r: 2.5, fill: COMPLETED, strokeWidth: 0 }} activeDot={{ r: 5 }} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </Card>
          </div>

          <div className="grid gap-5 xl:grid-cols-3">
            <Card className="p-5">
              <h2 className="text-sm font-semibold text-ink-800">Spend by model</h2>
              {data.models.length === 0 && <p className="mt-3 text-sm text-ink-400">No model calls in this period.</p>}
              <ul className="mt-4 space-y-3.5">
                {data.models.slice(0, 5).map((model) => (
                  <li key={model.model}>
                    <div className="flex items-baseline justify-between gap-3 text-sm">
                      <span className="truncate text-ink-700">{model.model}</span>
                      <span className="tabular shrink-0 font-medium text-ink-900">{fmtMoney(model.cost_usd, 2)}</span>
                    </div>
                    <ProgressBar className="mt-1.5" value={topSpend ? (model.cost_usd / topSpend) * 100 : 0} />
                    <p className="tabular mt-1 text-xs text-ink-400">{fmtNumber(model.calls)} calls</p>
                  </li>
                ))}
              </ul>
            </Card>

            <Card className="p-5">
              <div className="flex items-baseline justify-between gap-3">
                <h2 className="text-sm font-semibold text-ink-800">Failures by type</h2>
                <Link to="/failures" className="text-sm font-medium text-accent-700 hover:text-accent-800">
                  View all
                </Link>
              </div>
              {failures.length === 0 && (
                <p className="mt-3 text-sm text-ink-400">None recorded in this period. Run detection from the Failures page.</p>
              )}
              <ul className="mt-3 divide-y divide-line/70">
                {failures.map(([type, count]) => (
                  <li key={type} className="flex items-center justify-between py-2.5 text-sm">
                    <span className="text-ink-700">{humanize(type)}</span>
                    <span className="tabular font-medium text-ink-900">{fmtNumber(count)}</span>
                  </li>
                ))}
              </ul>
            </Card>

            <Card className="p-5">
              <div className="flex items-baseline justify-between gap-3">
                <h2 className="text-sm font-semibold text-ink-800">Objectives and budgets</h2>
                <Link to="/governance" className="text-sm font-medium text-accent-700 hover:text-accent-800">
                  View all
                </Link>
              </div>
              {slos.length + budgets.length === 0 && (
                <p className="mt-3 text-sm text-ink-400">None yet. Set a target success rate or a spending limit in Governance.</p>
              )}
              <ul className="mt-4 space-y-3.5">
                {slos.slice(0, 3).map((slo) => (
                  <li key={slo.slo_id}>
                    <div className="flex items-baseline justify-between gap-3 text-sm">
                      <span className="truncate text-ink-700">{slo.name}</span>
                      <span className="tabular shrink-0 font-medium text-ink-900">
                        {fmtPct(slo.success_rate)} / {fmtPct(slo.objective)}
                      </span>
                    </div>
                    <ProgressBar className="mt-1.5" value={(slo.success_rate ?? 0) * 100} tone={slo.meets_objective ? "success" : "danger"} />
                  </li>
                ))}
                {budgets.slice(0, 3).map((budget) => (
                  <li key={budget.budget_id}>
                    <div className="flex items-baseline justify-between gap-3 text-sm">
                      <span className="truncate text-ink-700">{budget.name}</span>
                      <span className="tabular shrink-0 font-medium text-ink-900">
                        {fmtMoney(budget.spend_usd, 2)} / {fmtMoney(budget.limit_usd, 2)}
                      </span>
                    </div>
                    <ProgressBar
                      className="mt-1.5"
                      value={budget.utilization * 100}
                      tone={budget.utilization >= 1 ? "danger" : budget.utilization >= budget.alert_threshold ? "warning" : "success"}
                    />
                  </li>
                ))}
              </ul>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
