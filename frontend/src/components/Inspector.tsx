import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../lib/api";
import { fmtMoney, fmtMs, fmtNumber, relTime } from "../lib/format";
import { stepLabel, type NetworkLine, type RunRow, type Scope } from "../lib/network";
import type { Overview, Period } from "../lib/overview";
import { ChartTooltip, ProgressBar, Segmented, cn, humanize } from "./ui";

const LIMIT = 25;
const axis = { axisLine: false, tickLine: false, tick: { fontSize: 13, fill: "#46536a" } } as const;

export function analyticsQuery(period: Period, scope: Scope, until: string | null, extra: Record<string, string> = {}): string {
  const params = new URLSearchParams({ window: period, ...extra });
  if (scope.agent) params.set("agent", scope.agent);
  if (scope.step) params.set("step", scope.step);
  if (until) params.set("until", until);
  return params.toString();
}

type Part = { name: string; label: string; color?: string; stopped: number; runs: number; p95?: number | null };

/** What the selection is made of: agents, or the steps of one agent. Each row narrows it further. */
function parts(lines: NetworkLine[], scope: Scope, colors: Record<string, string>, overview?: Overview): Part[] {
  if (scope.agent && scope.step) return [];
  if (scope.agent) {
    const line = lines.find((item) => item.agent_name === scope.agent);
    return (line?.stops ?? []).map((stop) => ({
      name: stop.name,
      label: stepLabel(stop.name),
      stopped: stop.stopped,
      runs: stop.runs,
      p95: stop.latency_p95_ms,
    }));
  }
  return lines
    .flatMap((line): Part[] => {
      const base = { name: line.agent_name, label: line.agent_name, color: colors[line.agent_name] };
      if (!scope.step) {
        const p95 = overview?.agents.find((agent) => agent.agent_name === line.agent_name)?.latency_p95_ms;
        return [{ ...base, stopped: line.failed, runs: line.runs, p95 }];
      }
      const stop = line.stops.find((item) => item.name === scope.step);
      return stop ? [{ ...base, stopped: stop.stopped, runs: stop.runs, p95: stop.latency_p95_ms }] : [];
    })
    .sort((a, b) => b.stopped - a.stopped || b.runs - a.runs);
}

function Runs({
  period,
  scope,
  until,
  failedOnly,
  onFailedOnly,
  onOpen,
}: {
  period: Period;
  scope: Scope;
  until: string | null;
  failedOnly: boolean;
  onFailedOnly: (value: boolean) => void;
  onOpen: (id: string) => void;
}) {
  const query = analyticsQuery(period, scope, until, { failed_only: String(failedOnly), limit: String(LIMIT) });
  const { data: runs, error, isPlaceholderData } = useQuery<RunRow[]>({
    queryKey: ["runs", query],
    queryFn: () => api(`/analytics/runs?${query}`),
    placeholderData: keepPreviousData,
  });
  return (
    <div>
      <label className="flex items-center gap-2 text-sm text-ink-700">
        <input
          type="checkbox"
          className="h-4 w-4 accent-accent-600"
          checked={failedOnly}
          onChange={(event) => onFailedOnly(event.target.checked)}
        />
        {scope.step ? "Only runs that stopped here" : "Only failed runs"}
      </label>
      {error && (
        <p role="alert" className="mt-3 text-sm text-danger-700">
          {error.message}
        </p>
      )}
      {runs?.length === 0 && <p className="mt-4 text-base text-ink-600">No run matches.</p>}
      <ul
        aria-busy={isPlaceholderData}
        className={cn("mt-2 divide-y divide-line border-y border-line transition-opacity", isPlaceholderData && "pointer-events-none opacity-30")}
      >
        {runs?.map((run) => {
          const failed = run.status === "failed";
          return (
            <li key={run.id}>
              <button onClick={() => onOpen(run.id)} className="focus-ring flex w-full items-center gap-3 px-1 py-2 text-left hover:bg-surface-subtle">
                <span
                  aria-hidden
                  className={cn(
                    "grid h-5 w-5 shrink-0 place-items-center rounded-full border-4 bg-white text-xs font-bold leading-none",
                    failed ? "border-danger-600 text-danger-700" : "border-ink-900",
                  )}
                >
                  {failed ? "×" : ""}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[15px] font-semibold text-ink-900">{run.agent_name}</span>
                  <span className={cn("block truncate text-sm", failed ? "text-danger-700" : "text-ink-600")}>
                    {failed ? (run.stopped_at ? `Stopped at ${stepLabel(run.stopped_at)}` : "Failed, step not recorded") : humanize(run.status)}
                  </span>
                </span>
                <span className="tabular shrink-0 text-right text-sm text-ink-600">
                  <span className="block">{relTime(run.started_at)}</span>
                  <span className="block">{fmtMs(run.duration_ms)}</span>
                </span>
              </button>
            </li>
          );
        })}
      </ul>
      {runs?.length === LIMIT && <p className="mt-2 text-sm text-ink-500">The {LIMIT} latest runs are listed.</p>}
    </div>
  );
}

function Trends({ overview, period }: { overview: Overview; period: Period }) {
  const series = overview.series.map((bucket) => ({
    ...bucket,
    label: new Date(bucket.start).toLocaleString(
      undefined,
      period === "24h" ? { hour: "2-digit", minute: "2-digit" } : { month: "short", day: "numeric" },
    ),
  }));
  const failures = Object.entries(overview.failure_counts);
  return (
    <div>
      <h3 className="text-base font-bold text-ink-900">P95 duration of a run</h3>
      <p className="text-sm text-ink-600">95% of runs were faster. Gaps mean no finished run.</p>
      <div role="img" aria-label={`P95 run duration is ${fmtMs(overview.current.latency_p95_ms)} for this selection`} className="mt-2 h-44">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={series} margin={{ left: 0, right: 16, top: 6, bottom: 0 }}>
            <CartesianGrid vertical={false} stroke="#dde3e8" />
            <XAxis dataKey="label" minTickGap={40} {...axis} />
            <YAxis width={52} tickFormatter={(value: number) => (value >= 1000 ? `${value / 1000} s` : `${value} ms`)} {...axis} />
            <Tooltip content={<ChartTooltip format={fmtMs} />} />
            <Line type="linear" dataKey="latency_p95_ms" name="P95 duration" stroke="#0a6fb4" strokeWidth={2.5} dot={{ r: 2.5 }} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <h3 className="mt-5 text-base font-bold text-ink-900">Failures by type</h3>
      {failures.length === 0 && <p className="mt-1 text-sm text-ink-600">None detected in these runs.</p>}
      <ul className="mt-1 divide-y divide-line">
        {failures.map(([type, count]) => (
          <li key={type} className="flex justify-between py-2 text-base text-ink-800">
            {humanize(type)} <b className="tabular text-ink-900">{fmtNumber(count)}</b>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Costs({ overview, scope }: { overview: Overview; scope: Scope }) {
  const top = Math.max(0, ...overview.models.map((model) => model.cost_usd));
  return (
    <div>
      <p className="text-sm text-ink-600">
        {fmtMoney(overview.current.cost_usd, 2)} spent by {scope.step ? "the runs that reached this step" : "these runs"}.
      </p>
      {overview.models.length === 0 && <p className="mt-3 text-base text-ink-600">No model call was recorded.</p>}
      <ul className="mt-3 space-y-3.5">
        {overview.models.map((model) => (
          <li key={model.model}>
            <div className="flex items-baseline justify-between gap-3 text-[15px]">
              <span className="truncate text-ink-800">{model.model}</span>
              <span className="tabular shrink-0 text-ink-600">
                {fmtNumber(model.calls)} calls, <b className="text-ink-900">{fmtMoney(model.cost_usd, 2)}</b>
              </span>
            </div>
            <ProgressBar className="mt-1" value={top ? (model.cost_usd / top) * 100 : 0} />
          </li>
        ))}
      </ul>
    </div>
  );
}

type Tab = "runs" | "trends" | "costs";

/** Everything about the current selection: what it is made of, its runs, trends and costs. */
export function Inspector({
  lines,
  scope,
  colors,
  period,
  until,
  overview,
  failedOnly,
  onFailedOnly,
  onScope,
  onOpen,
}: {
  lines: NetworkLine[];
  scope: Scope;
  colors: Record<string, string>;
  period: Period;
  until: string | null;
  overview?: Overview;
  failedOnly: boolean;
  onFailedOnly: (value: boolean) => void;
  onScope: (scope: Scope) => void;
  onOpen: (id: string) => void;
}) {
  const [tab, setTab] = useState<Tab>("runs");
  const rows = parts(lines, scope, colors, overview);
  const inScope = lines.filter((line) => !scope.agent || line.agent_name === scope.agent);
  const stops = inScope.flatMap((line) => line.stops.filter((stop) => stop.name === scope.step));
  const total = (values: number[]) => values.reduce((sum, value) => sum + value, 0);
  const runs = total(scope.step ? stops.map((stop) => stop.runs) : inScope.map((line) => line.runs));
  const stopped = total(scope.step ? stops.map((stop) => stop.stopped) : inScope.map((line) => line.failed));

  return (
    <div>
      <h2 className="break-words text-[22px] font-extrabold leading-tight tracking-tight text-ink-900">
        {scope.step ? stepLabel(scope.step) : (scope.agent ?? "All agents")}
      </h2>
      {scope.step && scope.agent && <p className="mt-0.5 break-all text-base font-semibold text-ink-700">for {scope.agent}</p>}
      <p className="mt-1 text-base text-ink-600">
        {scope.step
          ? `${fmtNumber(stopped)} of the ${fmtNumber(runs)} runs that reached this step stopped here.`
          : `${fmtNumber(stopped)} of ${fmtNumber(runs)} runs failed.`}
      </p>

      {rows.length > 0 && (
        <table className="mt-3 w-full border-t-[3px] border-ink-900 text-[15px]">
          <thead>
            <tr className="text-left text-sm text-ink-600">
              <th className="border-b border-line py-1.5 font-semibold">{scope.agent ? "Step" : "Agent"}</th>
              <th className="border-b border-line py-1.5 text-right font-semibold">{scope.agent || scope.step ? "Stopped" : "Failed"}</th>
              {!until && <th className="border-b border-line py-1.5 pl-2 text-right font-semibold">P95 time</th>}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.name} className="group hover:bg-surface-subtle">
                <td className="border-b border-line p-0">
                  <button
                    onClick={() => onScope(scope.agent ? { ...scope, step: row.name } : { ...scope, agent: row.name })}
                    className="focus-ring flex w-full items-center gap-2 py-1.5 text-left text-ink-900 group-hover:underline group-hover:underline-offset-4"
                  >
                    {!scope.agent && <span aria-hidden className="h-2.5 w-5 shrink-0 bg-ink-300" style={{ background: row.color }} />}
                    <span className="break-all">{row.label}</span>
                  </button>
                </td>
                <td className={cn("tabular whitespace-nowrap border-b border-line text-right font-bold", row.stopped ? "text-danger-700" : "text-ink-900")}>
                  {row.stopped} / {row.runs}
                </td>
                {!until && (
                  <td className="tabular whitespace-nowrap border-b border-line pl-2 text-right text-ink-700">{fmtMs(row.p95)}</td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <div className="mt-5">
        <Segmented<Tab>
          label="Details of the selection"
          value={tab}
          onChange={setTab}
          options={[
            { value: "runs", label: "Runs" },
            { value: "trends", label: "Trends" },
            { value: "costs", label: "Costs" },
          ]}
        />
        <div className="mt-3">
          {tab === "runs" && (
            <Runs period={period} scope={scope} until={until} failedOnly={failedOnly} onFailedOnly={onFailedOnly} onOpen={onOpen} />
          )}
          {tab === "trends" && overview && <Trends overview={overview} period={period} />}
          {tab === "costs" && overview && <Costs overview={overview} scope={scope} />}
        </div>
      </div>
    </div>
  );
}
