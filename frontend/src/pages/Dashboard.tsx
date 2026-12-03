import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import {
  Activity,
  ArrowUpRight,
  BarChart3,
  CircleCheck,
  DollarSign,
  RefreshCw,
  ShieldCheck,
  Timer,
  TriangleAlert,
  Wallet,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Area,
  AreaChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api, apiList } from "../lib/api";
import { durationMs, fmtMoney, fmtMs, fmtNumber, fmtPct, relTime } from "../lib/format";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  ChartTooltip,
  EmptyState,
  PageHeader,
  PageSkeleton,
  ProgressBar,
  StatCard,
  StatusBadge,
  Table,
  Td,
  Th,
  buttonClass,
} from "../components/ui";

type Summary = {
  total_traces: number;
  success_rate: number;
  avg_latency_ms: number;
  total_cost_usd: number;
  total_tokens: number;
  failure_counts: Record<string, number>;
  model_usage: { model: string; calls: number; cost_usd: number }[];
  latency_histogram: { bucket: string; count: number }[];
};

type Trace = {
  id: string;
  agent_name: string;
  status: string;
  started_at: string;
  ended_at: string | null;
  total_tokens: number;
  total_cost_usd: number;
};

type SLOStatus = {
  slo_id: string;
  name: string;
  agent_name: string | null;
  objective: number;
  status: string;
  meets_objective: boolean;
  success_rate: number | null;
  latency_p95_ms: number;
  burn_rate: number | null;
};

type BudgetStatus = {
  budget_id: string;
  name: string;
  agent_name: string | null;
  period: string;
  limit_usd: number;
  spend_usd: number;
  remaining_usd: number;
  utilization: number;
  alert_threshold: number;
  hard_stop: boolean;
  status: string;
};

export default function Dashboard() {
  const navigate = useNavigate();

  const { data, isLoading, refetch, isFetching } = useQuery<Summary>({
    queryKey: ["summary"],
    queryFn: () => api("/analytics/summary"),
  });
  const { data: tracePage } = useQuery<{ items: Trace[]; total: number }>({
    queryKey: ["traces", "recent"],
    queryFn: () => api("/traces?limit=6"),
  });
  const { data: slos } = useQuery<SLOStatus[]>({
    queryKey: ["slo-status"],
    queryFn: () => apiList("/slos/status"),
  });
  const { data: budgets } = useQuery<BudgetStatus[]>({
    queryKey: ["budget-status"],
    queryFn: () => apiList("/budgets/status"),
  });

  if (isLoading || !data) return <PageSkeleton />;

  const totalCalls = data.model_usage.reduce((sum, item) => sum + item.calls, 0);
  const failures = Object.entries(data.failure_counts);
  const atRisk = (slos ?? []).filter((s) => !s.meets_objective).length;
  const overBudget = (budgets ?? []).filter((b) => b.utilization >= 1).length;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Control plane"
        title="Reliability overview"
        description="Live telemetry, quality and spend across every agent in this workspace."
        actions={
          <>
            <Button variant="secondary" onClick={() => refetch()}>
              <RefreshCw size={14} className={isFetching ? "animate-spin" : undefined} />
              Refresh
            </Button>
            <Link to="/traces" className={buttonClass("primary")}>
              <Activity size={14} /> Explore traces
            </Link>
          </>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          index={0}
          label="Traces"
          value={fmtNumber(data.total_traces)}
          icon={Activity}
          hint="Recorded in this workspace"
        />
        <StatCard
          index={1}
          label="Success rate"
          value={fmtPct(data.success_rate)}
          icon={CircleCheck}
          tone="success"
          hint="Completed traces vs. total"
        />
        <StatCard
          index={2}
          label="Avg. latency"
          value={fmtMs(data.avg_latency_ms)}
          icon={Timer}
          hint="Mean end-to-end trace latency"
        />
        <StatCard
          index={3}
          label="Total spend"
          value={fmtMoney(data.total_cost_usd, 4)}
          icon={DollarSign}
          tone="warning"
          hint={`${fmtNumber(data.total_tokens)} tokens processed`}
        />
      </div>

      <div className="grid gap-5 xl:grid-cols-12">
        <div className="space-y-5 xl:col-span-8">
          <Card>
            <CardHeader
              title="Model usage"
              description="Calls routed per model in the current window"
              action={<Badge tone="neutral">{fmtNumber(totalCalls)} calls</Badge>}
            />
            <div className="h-[268px] px-2 pb-3 pt-4">
              {data.model_usage.length === 0 ? (
                <EmptyState
                  icon={BarChart3}
                  title="No model calls yet"
                  description="Ingest traces with LLM spans to see routing volume per model."
                  className="h-full border-0 bg-transparent py-6"
                />
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={data.model_usage}
                    layout="vertical"
                    margin={{ left: 4, right: 20, top: 4, bottom: 4 }}
                    barCategoryGap={12}
                  >
                    <defs>
                      <linearGradient id="modelBar" x1="0" y1="0" x2="1" y2="0">
                        <stop offset="0%" stopColor="#8580ff" />
                        <stop offset="100%" stopColor="#5a45e8" />
                      </linearGradient>
                    </defs>
                    <CartesianGrid horizontal={false} stroke="#eef0f6" />
                    <XAxis
                      type="number"
                      allowDecimals={false}
                      axisLine={false}
                      tickLine={false}
                      tick={{ fontSize: 10, fill: "#8b97ad" }}
                    />
                    <YAxis
                      type="category"
                      dataKey="model"
                      width={132}
                      axisLine={false}
                      tickLine={false}
                      tick={{ fontSize: 11, fill: "#5d6b85" }}
                    />
                    <Tooltip content={<ChartTooltip />} cursor={{ fill: "#f6f7fb" }} />
                    <Bar dataKey="calls" name="Calls" fill="url(#modelBar)" radius={[0, 6, 6, 0]} barSize={16} />
                  </BarChart>
                </ResponsiveContainer>
              )}
            </div>
          </Card>

          <Card>
            <CardHeader
              title="Latency distribution"
              description="Trace count by latency bucket"
              action={<Badge tone="accent">avg {fmtMs(data.avg_latency_ms)}</Badge>}
            />
            <div className="h-[236px] px-2 pb-3 pt-4">
              {data.latency_histogram.length === 0 ? (
                <EmptyState
                  icon={Timer}
                  title="No latency samples"
                  description="Latency buckets appear once spans are finalized."
                  className="h-full border-0 bg-transparent py-6"
                />
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={data.latency_histogram} margin={{ left: 0, right: 16, top: 4, bottom: 4 }}>
                    <defs>
                      <linearGradient id="latencyFill" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor="#6c5cf7" stopOpacity={0.26} />
                        <stop offset="100%" stopColor="#6c5cf7" stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid vertical={false} stroke="#eef0f6" />
                    <XAxis
                      dataKey="bucket"
                      axisLine={false}
                      tickLine={false}
                      angle={-22}
                      textAnchor="end"
                      height={48}
                      tickMargin={6}
                      tick={{ fontSize: 9, fill: "#8b97ad" }}
                    />
                    <YAxis
                      allowDecimals={false}
                      axisLine={false}
                      tickLine={false}
                      width={32}
                      tick={{ fontSize: 10, fill: "#8b97ad" }}
                    />
                    <Tooltip content={<ChartTooltip />} />
                    <Area
                      type="monotone"
                      dataKey="count"
                      name="Traces"
                      stroke="#6c5cf7"
                      strokeWidth={2}
                      fill="url(#latencyFill)"
                    />
                  </AreaChart>
                </ResponsiveContainer>
              )}
            </div>
          </Card>
        </div>

        <div className="space-y-5 xl:col-span-4">
          <Card className="p-5">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold text-ink-800">Service objectives</h2>
                <p className="mt-0.5 text-xs text-ink-400">
                  {(slos ?? []).length} tracked · {atRisk} at risk
                </p>
              </div>
              <Link to="/governance" className="text-[11px] font-medium text-accent-600 hover:text-accent-700">
                View all
              </Link>
            </div>
            <div className="mt-4 space-y-4">
              {(slos ?? []).slice(0, 3).map((slo) => (
                <div key={slo.slo_id} className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <p className="truncate text-xs font-medium text-ink-700">{slo.name}</p>
                    <StatusBadge status={slo.status} />
                  </div>
                  <div className="flex items-center justify-between text-[11px] text-ink-400">
                    <span className="truncate">{slo.agent_name ?? "All agents"}</span>
                    <span className="tabular">{fmtPct(slo.success_rate)} success</span>
                  </div>
                  <ProgressBar
                    value={(slo.success_rate ?? 0) * 100}
                    tone={slo.meets_objective ? "success" : "danger"}
                  />
                </div>
              ))}
              {(slos ?? []).length === 0 && (
                <div className="flex items-center gap-2 rounded-lg bg-ink-50 px-3 py-2.5 text-[11px] text-ink-400">
                  <ShieldCheck size={14} className="text-ink-300" /> No service objectives configured.
                </div>
              )}
            </div>
          </Card>

          <Card className="p-5">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold text-ink-800">Budgets</h2>
                <p className="mt-0.5 text-xs text-ink-400">
                  {(budgets ?? []).length} active · {overBudget} exceeded
                </p>
              </div>
              <Link to="/governance" className="text-[11px] font-medium text-accent-600 hover:text-accent-700">
                View all
              </Link>
            </div>
            <div className="mt-4 space-y-4">
              {(budgets ?? []).slice(0, 3).map((budget) => {
                const tone = budget.utilization >= 1 ? "danger" : budget.utilization >= budget.alert_threshold ? "warning" : "success";
                return (
                  <div key={budget.budget_id} className="space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <p className="truncate text-xs font-medium text-ink-700">{budget.name}</p>
                      <span className="tabular text-[11px] font-medium text-ink-500">
                        {fmtPct(budget.utilization, 0)}
                      </span>
                    </div>
                    <div className="flex items-center justify-between text-[11px] text-ink-400">
                      <span className="truncate capitalize">{budget.period}</span>
                      <span className="tabular">
                        {fmtMoney(budget.spend_usd, 2)} / {fmtMoney(budget.limit_usd, 2)}
                      </span>
                    </div>
                    <ProgressBar value={budget.utilization * 100} tone={tone} />
                  </div>
                );
              })}
              {(budgets ?? []).length === 0 && (
                <div className="flex items-center gap-2 rounded-lg bg-ink-50 px-3 py-2.5 text-[11px] text-ink-400">
                  <Wallet size={14} className="text-ink-300" /> No budgets configured.
                </div>
              )}
            </div>
          </Card>

          <Card className="p-5">
            <h2 className="text-sm font-semibold text-ink-800">Failure signals</h2>
            <p className="mt-0.5 text-xs text-ink-400">Detected in the current window</p>
            <div className="mt-4 space-y-2">
              {failures.map(([type, count]) => (
                <div
                  key={type}
                  className="flex items-center justify-between rounded-lg border border-line/70 px-3 py-2"
                >
                  <span className="flex items-center gap-2 text-xs text-ink-600">
                    <TriangleAlert size={13} className="text-warning-500" />
                    <span className="capitalize">{type.replace(/_/g, " ")}</span>
                  </span>
                  <span className="tabular text-xs font-semibold text-ink-800">{count}</span>
                </div>
              ))}
              {failures.length === 0 && (
                <div className="flex items-center gap-2 rounded-lg bg-success-50 px-3 py-2.5 text-[11px] text-success-700">
                  <CircleCheck size={14} /> No failures detected.
                </div>
              )}
            </div>
          </Card>
        </div>
      </div>

      <Card className="overflow-hidden">
        <CardHeader
          title="Recent traces"
          description="Latest activity across your agents"
          action={
            <Link to="/traces" className="text-[11px] font-medium text-accent-600 hover:text-accent-700">
              View all
            </Link>
          }
          className="pb-4"
        />
        <Table>
          <thead>
            <tr>
              <Th>Agent</Th>
              <Th>Status</Th>
              <Th>Started</Th>
              <Th className="text-right">Duration</Th>
              <Th className="text-right">Tokens</Th>
              <Th className="text-right">Cost</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {(tracePage?.items ?? []).map((trace) => (
              <tr
                key={trace.id}
                onClick={() => navigate(`/traces?trace=${trace.id}`)}
                className="cursor-pointer transition-colors hover:bg-surface-subtle/70"
              >
                <Td>
                  <div className="flex items-center gap-2.5">
                    <span className="grid h-7 w-7 place-items-center rounded-lg bg-accent-50 text-[10px] font-bold text-accent-600">
                      {trace.agent_name.slice(0, 2).toUpperCase()}
                    </span>
                    <span className="font-medium text-ink-800">{trace.agent_name}</span>
                  </div>
                </Td>
                <Td>
                  <StatusBadge status={trace.status} />
                </Td>
                <Td className="text-xs text-ink-400">{relTime(trace.started_at)}</Td>
                <Td className="tabular text-right text-xs">{fmtMs(durationMs(trace.started_at, trace.ended_at))}</Td>
                <Td className="tabular text-right text-xs">{fmtNumber(trace.total_tokens)}</Td>
                <Td className="tabular text-right text-xs">{fmtMoney(trace.total_cost_usd, 4)}</Td>
                <Td className="w-10">
                  <ArrowUpRight size={14} className="text-ink-300" />
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
        {(tracePage?.items ?? []).length === 0 && (
          <div className="px-5 pb-5">
            <EmptyState
              icon={Activity}
              title="No traces yet"
              description="Send telemetry through the ingest API or create a demo trace."
              action={
                <Link to="/traces" className={buttonClass("secondary", "sm")}>
                  Open traces
                </Link>
              }
            />
          </div>
        )}
      </Card>
    </div>
  );
}
