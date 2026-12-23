import { fmtMs } from "../lib/format";
import { stepLabel } from "../lib/network";
import { cn } from "./ui";

type Step = { id: string; name: string; kind: string; status: string; started_at: string; latency_ms: number };

/** Spans that only wrap other steps are left out, unless the run recorded nothing else. */
export function journeySteps<T extends Step>(spans: T[]): T[] {
  const inner = spans.filter((span) => span.kind !== "agent" && span.kind !== "chain");
  return [...(inner.length ? inner : spans)].sort((a, b) => Date.parse(a.started_at) - Date.parse(b.started_at));
}

/** One run drawn as a line: each step it reached, and where it ended. */
export function RunJourney({
  spans,
  status,
  selected,
  onSelect,
}: {
  spans: Step[];
  status: string;
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  const steps = journeySteps(spans);
  if (steps.length === 0) return null;
  return (
    <div className="overflow-x-auto">
      <ol className="flex min-w-max pb-1" aria-label="Steps of this run, in the order they started">
        {steps.map((step, index) => {
          const failed = step.status === "error";
          const last = index === steps.length - 1;
          return (
            <li key={step.id} className="relative w-36 shrink-0">
              <span
                aria-hidden
                className={cn("absolute top-[43px] h-2.5 bg-accent-600", index === 0 ? "left-1/2" : "left-0", last ? "right-1/2" : "right-0")}
              />
              <button
                onClick={() => onSelect(step.id)}
                aria-expanded={selected === step.id}
                className={cn("focus-ring relative flex w-full flex-col items-center px-1 pb-2 pt-1", selected === step.id && "bg-ink-900/10")}
              >
                <span className="block h-7 max-w-full truncate text-sm font-semibold text-ink-900" title={step.name}>
                  {stepLabel(step.name)}
                </span>
                <span
                  className={cn(
                    "grid h-6 w-6 place-items-center rounded-full border-[5px] bg-white text-xs font-bold leading-none",
                    failed ? "border-danger-600 text-danger-700" : "border-ink-900",
                  )}
                >
                  {failed ? "×" : ""}
                </span>
                <span className={cn("tabular mt-2 text-xs", failed ? "font-bold text-danger-700" : "text-ink-500")}>
                  {failed ? `Failed after ${fmtMs(step.latency_ms)}` : fmtMs(step.latency_ms)}
                </span>
              </button>
            </li>
          );
        })}
      </ol>
      <p className="mt-2 text-sm text-ink-500">
        {status === "failed" ? "The run failed." : status === "completed" ? "The run reached the end." : "The run has not finished."} Select a
        step to see its input and output.
      </p>
    </div>
  );
}
