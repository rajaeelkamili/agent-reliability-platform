import { useEffect, useMemo, useRef, useState } from "react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { ArrowRight, FlaskConical, Target, TrainTrack, X } from "lucide-react";
import { api, apiList } from "../lib/api";
import { fmtMoney, fmtMs, fmtNumber, fmtPct } from "../lib/format";
import {
  MAX_LINES,
  atTime,
  bucketEnd,
  headline,
  layoutNetwork,
  pickLines,
  scopeBuckets,
  stepLabel,
  type Network,
  type RunRow,
  type Scope,
} from "../lib/network";
import { change, limitAlerts, periodLabels, type BudgetStatus, type Change, type Overview, type Period, type SLOStatus } from "../lib/overview";
import { ExperimentForm, SloForm } from "../components/CreateForms";
import { Inspector, analyticsQuery } from "../components/Inspector";
import { NetworkMap, type Train } from "../components/NetworkMap";
import { RunPanel, useRun } from "../components/RunPanel";
import { TimeBar } from "../components/TimeBar";
import { EmptyState, PageSkeleton, buttonClass, cn } from "../components/ui";

const POLL_MS = 5_000;
const REPLAY_MS = 800;
const TRAIN_MS = 2_600;
const MAX_TRAINS = 8;

function Figure({ label, value, delta }: { label: string; value: string; delta: Change | null }) {
  return (
    <div>
      <dt className="text-sm text-white/85">{label}</dt>
      <dd className="tabular text-xl font-extrabold leading-tight text-white">
        {value}
        {delta && delta.direction !== "flat" && (
          <span className="ml-1.5 text-sm font-medium text-white/85">
            {delta.direction === "up" ? "up" : "down"} {delta.text}
          </span>
        )}
      </dd>
    </div>
  );
}

/** Follow runs as they finish. The first answer is only a starting point, never news. */
function useArrivals(enabled: boolean, onArrive: (runs: RunRow[]) => void) {
  const seen = useRef<Set<string> | null>(null);
  const { data } = useQuery<RunRow[]>({
    queryKey: ["arrivals"],
    queryFn: () => api("/analytics/runs?window=24h&limit=50"),
    refetchInterval: POLL_MS,
    enabled,
  });
  const handler = useRef(onArrive);
  handler.current = onArrive;
  useEffect(() => {
    if (!data) return;
    const known = seen.current;
    const id = (run: RunRow) => `${run.id}:${run.status}`;
    seen.current = new Set([...(known ?? []), ...data.map(id)]);
    if (!known) return;
    const fresh = data.filter((run) => !known.has(id(run)));
    if (fresh.length > 0) handler.current(fresh);
  }, [data]);
}

export default function Dashboard() {
  const client = useQueryClient();
  const [params, setParams] = useSearchParams();
  const requested = params.get("period");
  const period: Period = requested && requested in periodLabels ? (requested as Period) : "24h";
  const runId = params.get("run");
  const picked: Scope = { agent: params.get("agent"), step: params.get("step") };

  const [index, setIndex] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const [failedOnly, setFailedOnly] = useState(false);
  const [trains, setTrains] = useState<Train[]>([]);
  const [news, setNews] = useState("");
  const [creating, setCreating] = useState<"objective" | "experiment" | null>(null);
  const [created, setCreated] = useState<{ text: string; to: string } | null>(null);
  const shown = useRef<string[]>([]);
  const panel = useRef<HTMLElement>(null);
  const live = index === null;

  /** The selection lives in the address, so it can be shared and the Back button works. */
  const select = (next: Partial<Record<"agent" | "step" | "run", string | null>>) => {
    setParams((current) => {
      const updated = new URLSearchParams(current);
      for (const [key, value] of Object.entries(next)) {
        if (value) updated.set(key, value);
        else updated.delete(key);
      }
      return updated;
    });
    if (window.innerWidth < 1280 && (next.agent || next.step || next.run)) {
      requestAnimationFrame(() => panel.current?.scrollIntoView({ block: "nearest" }));
    }
  };
  const selectScope = (scope: Scope, stopped = 0) => {
    setFailedOnly(stopped > 0);
    select({ ...scope, run: null });
  };

  const network = useQuery<Network>({
    queryKey: ["network", period],
    queryFn: () => api(`/analytics/network?window=${period}`),
    placeholderData: keepPreviousData,
    refetchInterval: live ? 60_000 : false,
    refetchOnWindowFocus: live,
  });
  const until = live || !network.data ? null : bucketEnd(network.data, index).toISOString();
  const overviewQuery = analyticsQuery(period, picked, until);
  const overview = useQuery<Overview>({
    queryKey: ["overview", overviewQuery],
    queryFn: () => api(`/analytics/overview?${overviewQuery}`),
    placeholderData: keepPreviousData,
    refetchInterval: live ? 60_000 : false,
  });
  const { data: slos = [] } = useQuery<SLOStatus[]>({ queryKey: ["slo-status"], queryFn: () => apiList("/slos/status") });
  const { data: budgets = [] } = useQuery<BudgetStatus[]>({ queryKey: ["budget-status"], queryFn: () => apiList("/budgets/status") });
  const { data: run } = useRun(runId);

  const depart = (next: Train[]) => {
    setTrains((current) => [...current, ...next].slice(-MAX_TRAINS));
    const ids = new Set(next.map((train) => train.id));
    window.setTimeout(() => setTrains((current) => current.filter((train) => !ids.has(train.id))), TRAIN_MS);
  };

  useArrivals(live, (runs) => {
    for (const key of ["network", "overview", "runs"]) client.invalidateQueries({ queryKey: [key] });
    const finished = runs.filter((item) => item.status === "completed" || item.status === "failed");
    if (finished.length === 0) return;
    depart(
      finished
        .filter((item) => item.status === "completed" || item.stopped_at)
        .map((item) => ({ id: item.id, agent: item.agent_name, stoppedAt: item.status === "failed" ? item.stopped_at : null })),
    );
    const failed = finished.find((item) => item.status === "failed");
    setNews(
      failed
        ? `${failed.agent_name} stopped${failed.stopped_at ? ` at ${stepLabel(failed.stopped_at)}` : ""}`
        : `${finished.length} ${finished.length === 1 ? "run" : "runs"} just finished`,
    );
  });

  // Replay: one bucket after the other, with the runs of that bucket on the map.
  const size = network.data?.lines[0]?.runs_by_bucket.length ?? 0;
  useEffect(() => {
    if (!playing) return;
    if (index === null || index >= size - 1) {
      setPlaying(false);
      setIndex(null);
      return;
    }
    const timer = window.setTimeout(() => {
      const next = index + 1;
      depart(
        (network.data?.lines ?? []).flatMap((line): Train[] => {
          const stopped = line.stops.filter((stop) => stop.stopped_by_bucket[next] > 0);
          const went = line.runs_by_bucket[next] > line.failed_by_bucket[next];
          return [
            ...(went ? [{ id: `${next}:${line.agent_name}`, agent: line.agent_name, stoppedAt: null }] : []),
            ...stopped.map((stop) => ({ id: `${next}:${line.agent_name}:${stop.name}`, agent: line.agent_name, stoppedAt: stop.name })),
          ];
        }),
      );
      setIndex(next);
    }, REPLAY_MS);
    return () => window.clearTimeout(timer);
  }, [playing, index, size, network.data]);

  // Escape steps back: from the run, to the step, to the agent, to everything.
  useEffect(() => {
    const back = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || creating) return;
      const key = (["run", "step", "agent"] as const).find((name) => params.get(name));
      if (key) select({ [key]: null });
    };
    window.addEventListener("keydown", back);
    return () => window.removeEventListener("keydown", back);
  });

  const lines = useMemo(() => {
    const all = network.data?.lines ?? [];
    return live ? all : atTime(all, index);
  }, [network.data, live, index]);
  const layout = useMemo(() => {
    const chosen = pickLines(lines, shown.current, picked.agent);
    shown.current = chosen.map((line) => line.agent_name);
    return layoutNetwork(chosen);
  }, [lines, picked.agent]);

  if (network.error && !network.data) {
    return (
      <div className="bg-ink-900 px-4 pb-10 pt-4 text-white sm:px-6 lg:px-10">
        <h1 className="text-3xl font-extrabold">Runs could not be loaded</h1>
        <p className="mt-2 text-base">{network.error.message}</p>
        <button onClick={() => network.refetch()} className={buttonClass("accent", "md", "mt-5")}>
          Try again
        </button>
      </div>
    );
  }
  if (!network.data) {
    return (
      <div className="p-6">
        <PageSkeleton />
      </div>
    );
  }

  const data = network.data;
  const total = lines.reduce((sum, line) => sum + line.runs, 0);
  const title = !live && total === 0 ? "No runs yet at this time" : headline(lines, layout.stations, period);
  const alerts = limitAlerts(slos, budgets);
  const colors = Object.fromEntries(layout.lines.map((line) => [line.name, line.color]));
  const counts = Object.fromEntries(lines.map((line) => [line.agent_name, line]));
  // An open run lights up its own line and the step where it stopped.
  const stoppedAt = run?.status === "failed" ? run.spans.filter((span) => span.status === "error").at(-1)?.name : null;
  const onMap: Scope = runId && run ? { agent: run.agent_name, step: stoppedAt ?? null } : picked;
  const subject = run && runId ? run.agent_name : (picked.agent ?? undefined);
  const usedModel =
    (runId && run?.spans.find((span) => span.model)?.model) ||
    [...(overview.data?.models ?? [])].sort((a, b) => b.calls - a.calls)[0]?.model;
  const drawn = lines.filter((line) => colors[line.agent_name]);
  const hidden = drawn.reduce((sum, line) => sum + line.hidden_stops, 0);
  const unlocated = lines.reduce((sum, line) => sum + line.unlocated, 0);
  const notes = [
    lines.length > MAX_LINES && `${MAX_LINES} of ${lines.length} agents are drawn, those with the most failures first.`,
    hidden > 0 && `${hidden} less used ${hidden === 1 ? "step is" : "steps are"} not drawn.`,
    unlocated > 0 && `${unlocated} failed ${unlocated === 1 ? "run has" : "runs have"} no failing step on the map.`,
  ].filter(Boolean);
  const timeOf = (position: number) =>
    bucketEnd(data, position).toLocaleString(
      undefined,
      period === "24h" ? { hour: "2-digit", minute: "2-digit" } : { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" },
    );
  const current = overview.data?.current;
  const previous = live ? overview.data?.previous : undefined;
  const against = (key: "success_rate" | "latency_p95_ms" | "traces" | "cost_usd") =>
    current && previous ? change(current[key], previous[key], key === "success_rate" ? "points" : "percent") : null;

  return (
    <div className="flex flex-col xl:h-full">
      <div className="flex flex-wrap items-center justify-between gap-x-10 gap-y-3 bg-ink-900 px-4 pb-5 pt-1 sm:px-6 lg:px-10">
        <h1 className="text-balance text-[28px] font-extrabold leading-tight tracking-tight text-white">{title}</h1>
        {current && current.traces > 0 && (
          <dl
            className="grid grid-cols-2 gap-x-8 gap-y-2 sm:flex"
            title={live ? `Changes are against the previous ${periodLabels[period]}` : undefined}
          >
            <Figure label="Completed" value={fmtPct(current.success_rate)} delta={against("success_rate")} />
            <Figure label="P95 duration" value={fmtMs(current.latency_p95_ms)} delta={against("latency_p95_ms")} />
            <Figure label="Runs" value={fmtNumber(current.traces)} delta={against("traces")} />
            <Figure label="Spend" value={fmtMoney(current.cost_usd, 2)} delta={against("cost_usd")} />
          </dl>
        )}
      </div>

      <div className="grid xl:min-h-0 xl:flex-1 xl:grid-cols-[minmax(0,1fr)_420px]">
        <div className="flex min-w-0 flex-col xl:min-h-0">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 pt-3 sm:px-6 lg:px-10">
            <select
              aria-label="Agent"
              className="field w-60"
              value={picked.agent ?? ""}
              onChange={(event) => selectScope({ agent: event.target.value || null, step: null })}
            >
              <option value="">All agents</option>
              {data.lines.map((line) => (
                <option key={line.agent_name}>{line.agent_name}</option>
              ))}
              {picked.agent && !data.lines.some((line) => line.agent_name === picked.agent) && <option>{picked.agent}</option>}
            </select>
            {picked.step && (
              <button onClick={() => select({ step: null, run: null })} className={buttonClass("primary", "md")}>
                {stepLabel(picked.step)} <X size={15} aria-label="Clear this step" />
              </button>
            )}
            <p role="status" className="flex items-center gap-2 text-sm text-ink-600">
              <span aria-hidden className={cn("h-2.5 w-2.5 rounded-full", live ? "animate-pulse-soft bg-success-500" : "bg-ink-300")} />
              {live ? news || "Following new runs" : "Looking at the past"}
            </p>
            {alerts.length > 0 && (
              <Link to="/governance" title={alerts[0].detail} className={buttonClass("accent", "md", "ml-auto max-w-full")}>
                <span className="truncate">
                  {alerts[0].title}
                  {alerts.length > 1 && ` and ${alerts.length - 1} more`}
                </span>
                <ArrowRight size={15} className="shrink-0" aria-hidden />
              </Link>
            )}
          </div>

          <div className="min-h-0 flex-1 px-4 py-2 sm:px-6 lg:px-10">
            {data.lines.length === 0 ? (
              <EmptyState
                className="my-6"
                icon={TrainTrack}
                title="The map draws itself from your runs"
                description="Send runs with the Python SDK, REST or OpenTelemetry. They appear here as they arrive."
                action={
                  <Link to="/traces" className={buttonClass("accent")}>
                    Open traces
                  </Link>
                }
              />
            ) : (
              <NetworkMap
                layout={layout}
                scope={onMap}
                counts={counts}
                trains={trains}
                onAgent={(name) => {
                  const stop = counts[name]?.stops.find((item) => item.name === picked.step);
                  selectScope({ agent: picked.agent === name && !runId ? null : name, step: stop?.name ?? null }, stop?.stopped);
                }}
                onStep={(station) => {
                  const again = picked.step === station.name && !runId;
                  const onLine = station.members.some((member) => layout.lines[member.line].name === picked.agent);
                  selectScope({ agent: onLine ? picked.agent : null, step: again ? null : station.name }, again ? 0 : station.stopped);
                }}
              />
            )}
          </div>
          {data.lines.length > 0 && (
            <p className="px-4 pb-2 text-sm text-ink-500 sm:px-6 lg:px-10">Select a line or a station to filter everything. {notes.join(" ")}</p>
          )}
          <TimeBar
            buckets={scopeBuckets(data, picked)}
            index={index}
            playing={playing}
            period={period}
            timeOf={timeOf}
            onIndex={(value) => {
              setPlaying(false);
              setIndex(value >= size - 1 ? null : value);
            }}
            onPlay={() => {
              if (!playing && index === null) setIndex(0);
              setPlaying(!playing);
            }}
            onPeriod={(value) => {
              setPlaying(false);
              setIndex(null);
              setParams((old) => {
                const updated = new URLSearchParams(old);
                updated.set("period", value);
                return updated;
              });
            }}
            onLive={() => {
              setPlaying(false);
              setIndex(null);
            }}
          />
        </div>

        <section ref={panel} aria-label="Selection" className="flex min-w-0 flex-col bg-white xl:min-h-0 xl:border-l xl:border-line">
          <div className="min-h-0 flex-1 overflow-y-auto px-5 py-5">
            {runId ? (
              <RunPanel id={runId} color={run && colors[run.agent_name]} onBack={() => select({ run: null })} />
            ) : (
              <Inspector
                lines={lines}
                scope={picked}
                colors={colors}
                period={period}
                until={until}
                overview={overview.data}
                failedOnly={failedOnly}
                onFailedOnly={setFailedOnly}
                onScope={(scope) => selectScope(scope, failedOnly ? 1 : 0)}
                onOpen={(id) => select({ run: id })}
              />
            )}
          </div>
          <div className="sticky bottom-0 border-t border-line bg-white px-5 py-3">
            {created && (
              <p role="status" className="mb-2 text-sm text-success-700">
                {created.text}{" "}
                <Link to={created.to} className="font-semibold underline underline-offset-4">
                  Open it
                </Link>
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              <button onClick={() => setCreating("objective")} className={buttonClass("primary")}>
                <Target size={15} aria-hidden /> Set an objective
              </button>
              <button onClick={() => setCreating("experiment")} className={buttonClass("secondary")}>
                <FlaskConical size={15} aria-hidden /> Try another model
              </button>
            </div>
          </div>
        </section>
      </div>

      {creating === "objective" && (
        <SloForm
          agent={subject}
          onClose={() => setCreating(null)}
          onCreated={() => setCreated({ text: "Objective created.", to: "/governance" })}
        />
      )}
      {creating === "experiment" && (
        <ExperimentForm
          agent={subject}
          currentModel={usedModel}
          onClose={() => setCreating(null)}
          onCreated={() => setCreated({ text: "Experiment saved as a draft.", to: "/experiments" })}
        />
      )}
    </div>
  );
}
