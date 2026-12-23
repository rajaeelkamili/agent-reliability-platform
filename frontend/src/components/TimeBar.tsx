import type { CSSProperties } from "react";
import { Pause, Play } from "lucide-react";
import type { Bucket } from "../lib/network";
import { periodLabels, type Period } from "../lib/overview";
import { Segmented, buttonClass, cn } from "./ui";

/** Runs over time, and the control that takes the whole workspace back to an earlier moment. */
export function TimeBar({
  buckets,
  index,
  playing,
  period,
  timeOf,
  onIndex,
  onPlay,
  onPeriod,
  onLive,
}: {
  buckets: Bucket[];
  /** Bucket shown, or null when the workspace follows the present. */
  index: number | null;
  playing: boolean;
  period: Period;
  timeOf: (index: number) => string;
  onIndex: (index: number) => void;
  onPlay: () => void;
  onPeriod: (period: Period) => void;
  onLive: () => void;
}) {
  const last = buckets.length - 1;
  const current = index ?? last;
  const top = Math.max(1, ...buckets.map((bucket) => bucket.runs));
  const until = buckets.slice(0, current + 1);
  const runs = until.reduce((sum, bucket) => sum + bucket.runs, 0);
  const stopped = until.reduce((sum, bucket) => sum + bucket.stopped, 0);
  const moment = index === null ? "Now" : timeOf(current);

  return (
    <section aria-label="Time" className="border-t border-line bg-white px-4 py-3 sm:px-6 lg:px-10">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <button onClick={onPlay} disabled={last < 1} className={buttonClass("primary", "md", "w-28")}>
          {playing ? <Pause size={15} aria-hidden /> : <Play size={15} aria-hidden />}
          {playing ? "Pause" : "Replay"}
        </button>
        <Segmented
          label="Period"
          value={period}
          onChange={onPeriod}
          options={(Object.keys(periodLabels) as Period[]).map((value) => ({ value, label: periodLabels[value] }))}
        />
        <p className="tabular text-sm text-ink-600">
          <b className="text-ink-900">{moment}</b>, {runs} runs, {stopped} stopped
        </p>
        {index !== null && (
          <button onClick={onLive} className={buttonClass("accent", "md", "ml-auto")}>
            Back to now
          </button>
        )}
      </div>
      {last >= 1 && (
        <div className="mt-2">
          <div
            className="relative h-14 [container-type:inline-size] focus-within:ring-2 focus-within:ring-accent-600 focus-within:ring-offset-2"
            style={{ "--buckets": buckets.length } as CSSProperties}
          >
            <div className="flex h-full items-end" aria-hidden>
              {buckets.map((bucket, position) => (
                <div
                  key={position}
                  title={`${timeOf(position)}: ${bucket.runs} runs, ${bucket.stopped} stopped`}
                  className={cn(
                    "flex h-full flex-1 flex-col justify-end border-b-2 px-px",
                    position === current ? "border-ink-900 bg-ink-900/10" : "border-line",
                    position > current && "opacity-30",
                  )}
                >
                  <div className="bg-danger-600" style={{ height: `${(bucket.stopped / top) * 100}%` }} />
                  <div className="bg-accent-600" style={{ height: `${((bucket.runs - bucket.stopped) / top) * 100}%` }} />
                </div>
              ))}
            </div>
            <input
              type="range"
              className="time-range"
              aria-label="Go back in time"
              aria-valuetext={`${moment}, ${runs} runs, ${stopped} stopped`}
              min={0}
              max={last}
              value={current}
              onChange={(event) => onIndex(Number(event.target.value))}
            />
          </div>
          <div className="mt-1 flex justify-between text-xs text-ink-500">
            <span>{timeOf(0)}</span>
            <span className="flex gap-4">
              <span className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 bg-accent-600" /> Went on
              </span>
              <span className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 bg-danger-600" /> Stopped
              </span>
            </span>
            <span>Now</span>
          </div>
        </div>
      )}
    </section>
  );
}
