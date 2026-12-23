import { useState, type ReactNode } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { ArrowRight, TrainTrack } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, apiList } from "../lib/api";
import { fmtMoney, fmtMs, fmtNumber, fmtPct, relTime } from "../lib/format";
import {
  MAX_LINES,
  headline,
  layoutNetwork,
  lineStatus,
  stepLabel,
  worstStation,
  type Network,
  type NetworkMapLayout,
  type Station,
} from "../lib/network";
import {
  change,
  limitAlerts,
  periodLabels,
  type BudgetStatus,
  type Change,
  type Overview,
  type Period,
  type SLOStatus,
} from "../lib/overview";
import { NetworkMap } from "../components/NetworkMap";
import {
  Badge,
  Card,
  CardHeader,
  ChartTooltip,
  EmptyState,
  PageHeader,
  PageSkeleton,
  ProgressBar,
  Segmented,
  Table,
  Td,
  Th,
  buttonClass,
  humanize,
} from "../components/ui";

const COMPLETED = "#0a6fb4";
const FAILED = "#c8102e";
const GRID = "#dde3e8";
const axis = { axisLine: false, tickLine: false, tick: { fontSize: 13, fill: "#46536a" } } as const;

function Figure({ value, label, delta, period }: { value: ReactNode; label: string; delta: Change | null; period: Period }) {
  return (
    <div>
      <dt className="text-base font-semibold text-white/85">{label}</dt>
      <dd className="tabular text-[32px] font-extrabold leading-tight tracking-tight text-white">{value}</dd>
      <dd className="text-sm text-white/85">
        {!delta
          ? "Nothing to compare yet"
          : delta.direction === "flat"
            ? `Same as the previous ${periodLabels[period]}`
            : `${delta.direction === "up" ? "Up" : "Down"} ${delta.text} on the previous ${periodLabels[period]}`}
      </dd>
    </div>
  );
}

function StationPanel({ station, layout }: { station: Station; layout: NetworkMapLayout }) {
  const members = [...station.members].sort((a, b) => b.stop.stopped - a.stop.stopped);
  const last = members.find((member) => member.stop.last_stopped_trace_id)?.stop.last_stopped_trace_id;
  return (
    <section aria-live="polite" aria-labelledby="station-title" className="h-full bg-white px-5 py-6 sm:px-7">
      <h2 id="station-title" className="text-[26px] font-extrabold leading-tight tracking-tight text-ink-900">
        {stepLabel(station.name)}
      </h2>
      <p className="mt-2 text-base text-ink-600">
        {station.stopped === 0
          ? `All ${fmtNumber(station.runs)} runs that reached this step went on.`
          : `${fmtNumber(station.stopped)} of the ${fmtNumber(station.runs)} runs that reached this step stopped here.`}
      </p>
      <table className="mt-5 w-full border-t-[3px] border-ink-900 text-base">
        <thead>
          <tr className="text-left text-sm text-ink-500">
            <th className="border-b border-line py-2 pr-2 font-semibold">Agent</th>
            <th className="border-b border-line px-2 py-2 text-right font-semibold">Stopped</th>
            <th className="border-b border-line py-2 pl-2 text-right font-semibold">P95 time</th>
          </tr>
        </thead>
        <tbody>
          {members.map(({ line, stop }) => (
            <tr key={line}>
              <td className="border-b border-line py-2.5 pr-2">
                <span className="flex items-center gap-2">
                  <span className="h-2.5 w-5 shrink-0" style={{ background: layout.lines[line].color }} aria-hidden />
                  <span className="break-all text-ink-800">{layout.lines[line].name}</span>
                </span>
              </td>
              <td className="tabular whitespace-nowrap border-b border-line px-2 py-2.5 text-right font-bold text-ink-900">
                {stop.stopped} / {stop.runs}
              </td>
              <td className="tabular whitespace-nowrap border-b border-line py-2.5 pl-2 text-right text-ink-700">{fmtMs(stop.latency_p95_ms)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {last && (
        <Link to={`/traces?trace=${last}`} className={buttonClass("primary", "md", "mt-6 h-12 px-5 text-base")}>
          Open the last stopped run <ArrowRight size={17} aria-hidden />
        </Link>
      )}
    </section>
  );
}

function Legend({ items }: { items: [string, string][] }) {
  return (
    <div className="flex gap-4 text-sm text-ink-600">
      {items.map(([label, color]) => (
        <span key={label} className="flex items-center gap-1.5">
          <span className="h-3 w-3" style={{ background: color }} />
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
  const [picked, setPicked] = useState<string | null>(null);

  const overview = useQuery<Overview>({
    queryKey: ["overview", period],
    queryFn: () => api(`/analytics/overview?window=${period}`),
    placeholderData: keepPreviousData,
    refetchInterval: 60_000,
  });
  const network = useQuery<Network>({
    queryKey: ["network", period],
    queryFn: () => api(`/analytics/network?window=${period}`),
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

  const periodPicker = (
    <Segmented
      label="Period"
      value={period}
      onChange={(value) => setParams({ period: value }, { replace: true })}
      options={(Object.keys(periodLabels) as Period[]).map((value) => ({ value, label: periodLabels[value] }))}
    />
  );

  const error = overview.error ?? network.error;
  if (error && !(overview.data && network.data)) {
    return (
      <div className="space-y-6">
        <PageHeader title="Runs could not be loaded" description={error.message} actions={periodPicker} />
      </div>
    );
  }
  if (!overview.data || !network.data) return <PageSkeleton />;

  const { current, previous, series: buckets, models, failure_counts, bucket_hours, agents } = overview.data;
  const lines = network.data.lines;
  const layout = layoutNetwork(lines);
  const station = layout.stations.find((item) => item.key === picked) ?? worstStation(layout.stations);
  const alerts = limitAlerts(slos, budgets);
  const unlocated = lines.reduce((sum, line) => sum + line.unlocated, 0);
  const hiddenStops = lines.slice(0, MAX_LINES).reduce((sum, line) => sum + line.hidden_stops, 0);
  const notes = [
    lines.length > MAX_LINES && `The map shows the ${MAX_LINES} agents with the most failures, out of ${lines.length}.`,
    hiddenStops > 0 && `${hiddenStops} less used steps are not drawn.`,
    unlocated > 0 && `${unlocated} failed ${unlocated === 1 ? "run has" : "runs have"} no failing step recorded on the map.`,
  ].filter(Boolean);

  const series = buckets.map((bucket) => ({
    ...bucket,
    label: new Date(bucket.start).toLocaleString(
      undefined,
      period === "24h" ? { hour: "2-digit", minute: "2-digit" } : { month: "short", day: "numeric" },
    ),
  }));
  const topSpend = Math.max(...models.map((model) => model.cost_usd), 0);
  const failures = Object.entries(failure_counts);
  const every = bucket_hours === 24 ? "day" : bucket_hours === 1 ? "hour" : `${bucket_hours} hours`;

  return (
    <div className="space-y-10">
      <div>
        <PageHeader title={headline(lines, layout.stations, period)} actions={periodPicker}>
          {current.traces > 0 && (
            <dl className="mt-7 grid grid-cols-2 gap-x-8 gap-y-6 lg:grid-cols-4">
              <Figure label="Runs completed" value={fmtPct(current.success_rate)} delta={change(current.success_rate, previous.success_rate, "points")} period={period} />
              <Figure label="P95 duration" value={fmtMs(current.latency_p95_ms)} delta={change(current.latency_p95_ms, previous.latency_p95_ms, "percent")} period={period} />
              <Figure label="Runs" value={fmtNumber(current.traces)} delta={change(current.traces, previous.traces, "percent")} period={period} />
              <Figure label="Spend" value={fmtMoney(current.cost_usd, 2)} delta={change(current.cost_usd, previous.cost_usd, "percent")} period={period} />
            </dl>
          )}
        </PageHeader>

        {layout.stations.length > 0 && station && (
          <div className="-mx-4 grid sm:-mx-6 lg:-mx-10 xl:grid-cols-[minmax(0,1fr)_400px]">
            <div className="min-w-0 px-4 py-6 sm:px-6 lg:px-10">
              <NetworkMap layout={layout} selected={station.key} onSelect={setPicked} />
              <p className="mt-3 max-w-3xl text-sm leading-relaxed text-ink-500">
                Each line is an agent and each station a step of its work. Select a station to inspect it. {notes.join(" ")}
              </p>
            </div>
            <StationPanel station={station} layout={layout} />
          </div>
        )}
      </div>

      {alerts.length > 0 && (
        <section aria-label="Limits reached" className="divide-y divide-ink-900/20 bg-signal">
          {alerts.map((alert) => (
            <Link
              key={alert.id}
              to="/governance"
              className="focus-ring flex flex-wrap items-baseline gap-x-4 gap-y-1 px-5 py-4 text-ink-900 hover:bg-signal-dark sm:px-6"
            >
              <span className="text-lg font-extrabold">{alert.title}</span>
              <span className="text-base">{alert.detail}</span>
              <ArrowRight size={17} className="ml-auto self-center" aria-hidden />
            </Link>
          ))}
        </section>
      )}

      {current.traces === 0 ? (
        <EmptyState
          icon={TrainTrack}
          title="The map draws itself from your runs"
          description="Send runs with the Python SDK, REST or OpenTelemetry, or choose a longer period."
          action={
            <Link to="/traces" className={buttonClass("accent")}>
              Open traces
            </Link>
          }
        />
      ) : (
        <>
          <Card>
            <CardHeader title="Agents" description={`Last ${periodLabels[period]}, most failures first`} className="pb-3" />
            <Table>
              <thead>
                <tr>
                  <Th>Agent</Th>
                  <Th>Status</Th>
                  <Th className="text-right">Failed</Th>
                  <Th className="text-right">Failure rate</Th>
                  <Th className="text-right">Previous {periodLabels[period]}</Th>
                  <Th className="text-right">P95 duration</Th>
                  <Th className="text-right">Last failure</Th>
                </tr>
              </thead>
              <tbody>
                {agents.map((agent) => {
                  const status = lineStatus(agent.failed, agent.traces);
                  const line = layout.lines.find((item) => item.name === agent.agent_name);
                  return (
                    <tr key={agent.agent_name}>
                      <Td>
                        <span className="flex items-center gap-2.5 font-semibold text-ink-900">
                          <span className="h-3 w-6 shrink-0 bg-ink-300" style={{ background: line?.color }} aria-hidden />
                          {agent.agent_name}
                        </span>
                      </Td>
                      <Td>
                        <Badge tone={status.tone}>{status.label}</Badge>
                      </Td>
                      <Td className="tabular text-right">
                        {agent.failed} of {agent.traces}
                      </Td>
                      <Td className="tabular text-right font-semibold text-ink-900">
                        {agent.success_rate === null ? "—" : fmtPct(1 - agent.success_rate)}
                      </Td>
                      <Td className="tabular text-right">
                        {agent.previous_success_rate === null ? "—" : fmtPct(1 - agent.previous_success_rate)}
                      </Td>
                      <Td className="tabular text-right">{fmtMs(agent.latency_p95_ms)}</Td>
                      <Td className="text-right">
                        {agent.last_failed_trace_id ? (
                          <Link
                            to={`/traces?trace=${agent.last_failed_trace_id}`}
                            className="font-semibold text-accent-700 underline underline-offset-4"
                          >
                            {relTime(agent.last_failed_at)}
                          </Link>
                        ) : (
                          "None"
                        )}
                      </Td>
                    </tr>
                  );
                })}
              </tbody>
            </Table>
          </Card>

          <div className="grid gap-6 xl:grid-cols-2">
            <Card>
              <CardHeader title={`Runs per ${every}`} action={<Legend items={[["Completed", COMPLETED], ["Failed", FAILED]]} />} />
              <div
                role="img"
                aria-label={`${current.completed} completed and ${current.failed} failed runs in the last ${periodLabels[period]}`}
                className="h-64 px-2 pb-3 pt-4"
              >
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={series} margin={{ left: 0, right: 28, top: 4, bottom: 0 }} barCategoryGap="20%">
                    <CartesianGrid vertical={false} stroke={GRID} />
                    <XAxis dataKey="label" minTickGap={36} {...axis} />
                    <YAxis allowDecimals={false} width={36} {...axis} />
                    <Tooltip content={<ChartTooltip />} cursor={{ fill: "#eef3f1" }} />
                    <Bar dataKey="completed" name="Completed" stackId="runs" fill={COMPLETED} maxBarSize={22} stroke="#fff" />
                    <Bar dataKey="failed" name="Failed" stackId="runs" fill={FAILED} maxBarSize={22} stroke="#fff" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>

            <Card>
              <CardHeader title={`P95 duration per ${every}`} description="95% of runs were faster. Gaps mean no finished run." />
              <div
                role="img"
                aria-label={`P95 run duration is ${fmtMs(current.latency_p95_ms)} over the last ${periodLabels[period]}`}
                className="h-60 px-2 pb-3 pt-4"
              >
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={series} margin={{ left: 0, right: 28, top: 4, bottom: 0 }}>
                    <CartesianGrid vertical={false} stroke={GRID} />
                    <XAxis dataKey="label" minTickGap={36} {...axis} />
                    <YAxis width={56} tickFormatter={(value: number) => (value >= 1000 ? `${value / 1000} s` : `${value} ms`)} {...axis} />
                    <Tooltip content={<ChartTooltip format={fmtMs} />} />
                    <Line type="linear" dataKey="latency_p95_ms" name="P95 duration" stroke={COMPLETED} strokeWidth={2.5} dot={{ r: 3, fill: "#fff", stroke: COMPLETED, strokeWidth: 2 }} activeDot={{ r: 5 }} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </Card>
          </div>

          <div className="grid gap-6 md:grid-cols-2">
            <Card className="p-5">
              <h2 className="text-lg font-bold text-ink-900">Spend by model</h2>
              {models.length === 0 && <p className="mt-3 text-base text-ink-500">No model calls in this period.</p>}
              <ul className="mt-4 space-y-4">
                {models.slice(0, 6).map((model) => (
                  <li key={model.model}>
                    <div className="flex items-baseline justify-between gap-3 text-base">
                      <span className="truncate text-ink-800">{model.model}</span>
                      <span className="tabular shrink-0 text-ink-600">
                        {fmtNumber(model.calls)} calls, <b className="text-ink-900">{fmtMoney(model.cost_usd, 2)}</b>
                      </span>
                    </div>
                    <ProgressBar className="mt-1.5" value={topSpend ? (model.cost_usd / topSpend) * 100 : 0} />
                  </li>
                ))}
              </ul>
            </Card>

            <Card className="p-5">
              <div className="flex items-baseline justify-between gap-3">
                <h2 className="text-lg font-bold text-ink-900">Failures by type</h2>
                <Link to="/failures" className="font-semibold text-accent-700 underline underline-offset-4">
                  View all
                </Link>
              </div>
              {failures.length === 0 && (
                <p className="mt-3 text-base text-ink-500">None recorded in this period. Run detection from the Failures page.</p>
              )}
              <ul className="mt-3 divide-y divide-line">
                {failures.map(([type, count]) => (
                  <li key={type} className="flex items-center justify-between py-3 text-base">
                    <span className="text-ink-800">{humanize(type)}</span>
                    <span className="tabular font-bold text-ink-900">{fmtNumber(count)}</span>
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
