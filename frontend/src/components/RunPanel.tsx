import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { api } from "../lib/api";
import { durationMs, fmtDate, fmtMoney, fmtMs } from "../lib/format";
import { stepLabel } from "../lib/network";
import { journeySteps } from "./RunJourney";
import { StatusBadge, buttonClass, cn } from "./ui";

type Span = {
  id: string;
  name: string;
  kind: string;
  status: string;
  started_at: string;
  latency_ms: number;
  model: string | null;
  error: string | null;
  input: unknown;
  output: unknown;
};

export type RunDetail = {
  id: string;
  agent_name: string;
  status: string;
  started_at: string;
  ended_at: string | null;
  total_cost_usd: number;
  spans: Span[];
};

export function useRun(id: string | null) {
  return useQuery<RunDetail>({ queryKey: ["trace", id], queryFn: () => api(`/traces/${id}`), enabled: !!id });
}

function Payload({ label, value }: { label: string; value: unknown }) {
  if (value === null || value === undefined) return null;
  return (
    <div>
      <p className="text-xs font-semibold text-ink-500">{label}</p>
      <pre tabIndex={0} className="focus-ring mt-1 max-h-40 overflow-auto whitespace-pre-wrap break-words bg-surface-subtle p-2 text-xs text-ink-700">
        {JSON.stringify(value, null, 2)}
      </pre>
    </div>
  );
}

/** One run beside the map: its steps from top to bottom, opened where it stopped. */
export function RunPanel({ id, color, onBack }: { id: string; color?: string; onBack: () => void }) {
  const { data: run, error } = useRun(id);
  const [picked, setPicked] = useState<{ run: string; step: string | null } | null>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const loaded = run?.id;

  useEffect(() => {
    if (loaded) title.current?.focus();
  }, [loaded]);

  const steps = journeySteps(run?.spans ?? []);
  const failing = steps.filter((step) => step.status === "error").at(-1)?.id ?? null;
  const open = picked?.run === id ? picked.step : failing;

  return (
    <div>
      <button onClick={onBack} className={buttonClass("secondary", "sm")}>
        <ArrowLeft size={14} aria-hidden /> Back to the list
      </button>
      {error && (
        <p role="alert" className="mt-4 text-base text-danger-700">
          This run could not be loaded. {error.message}
        </p>
      )}
      {!run && !error && <div className="mt-4 h-48 animate-pulse bg-ink-100" aria-busy="true" aria-label="Loading the run" />}
      {run && (
        <>
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <h2 ref={title} tabIndex={-1} className="break-all text-[22px] font-extrabold leading-tight tracking-tight text-ink-900 outline-none">
              {run.agent_name}
            </h2>
            <StatusBadge status={run.status} />
          </div>
          <p className="tabular mt-1 text-sm text-ink-600">
            {fmtDate(run.started_at)}, {run.ended_at ? fmtMs(durationMs(run.started_at, run.ended_at)) : "not finished"}, {fmtMoney(run.total_cost_usd, 4)}
          </p>

          {steps.length === 0 && <p className="mt-5 text-base text-ink-600">This run recorded no step.</p>}
          <ol className="mt-5" aria-label="Steps of this run, in the order they started">
            {steps.map((step, index) => {
              const failed = step.status === "error";
              const expanded = open === step.id;
              return (
                <li key={step.id} className="relative pl-9">
                  {index < steps.length - 1 && (
                    <span aria-hidden className="absolute -bottom-5 left-[7px] top-5 w-2.5 bg-ink-500" style={{ background: color }} />
                  )}
                  <span
                    aria-hidden
                    className={cn(
                      "absolute left-0 top-2 grid h-6 w-6 place-items-center rounded-full border-[5px] bg-white text-xs font-bold leading-none",
                      failed ? "border-danger-600 text-danger-700" : "border-ink-900",
                    )}
                  >
                    {failed ? "×" : ""}
                  </span>
                  <button
                    onClick={() => setPicked({ run: id, step: expanded ? null : step.id })}
                    aria-expanded={expanded}
                    className="focus-ring flex min-h-10 w-full items-baseline justify-between gap-3 px-2 py-2 text-left hover:bg-surface-subtle"
                  >
                    <span className="text-base font-semibold text-ink-900">{stepLabel(step.name)}</span>
                    <span className={cn("tabular shrink-0 text-sm", failed ? "font-bold text-danger-700" : "text-ink-600")}>
                      {failed ? `Failed after ${fmtMs(step.latency_ms)}` : fmtMs(step.latency_ms)}
                    </span>
                  </button>
                  {expanded && (
                    <div className="space-y-3 px-2 pb-4">
                      {step.error && <p className="border-l-4 border-danger-600 bg-danger-50 px-3 py-2 text-sm text-danger-700">{step.error}</p>}
                      {step.model && <p className="text-sm text-ink-600">Model: {step.model}</p>}
                      <Payload label="Input" value={step.input} />
                      <Payload label="Output" value={step.output} />
                      {!step.error && !step.model && !step.input && !step.output && (
                        <p className="text-sm text-ink-600">Nothing else was recorded for this step.</p>
                      )}
                    </div>
                  )}
                </li>
              );
            })}
          </ol>
          <Link to={`/traces?trace=${run.id}`} className="mt-4 inline-block font-semibold text-accent-700 underline underline-offset-4">
            Open the full trace
          </Link>
        </>
      )}
    </div>
  );
}
