import { useEffect, useRef, type KeyboardEvent } from "react";
import { stepLabel, type NetworkMapLayout, type Scope, type Station } from "../lib/network";
import { cn } from "./ui";

/** A run seen arriving: it goes to the end of its line, or to the step where it stopped. */
export type Train = { id: string; agent: string; stoppedAt: string | null };

/** With an agent selected, its stations count its own runs only. */
function countsFor(station: Station, layout: NetworkMapLayout, agent: string | null): { runs: number; stopped: number } {
  return station.members.find((member) => layout.lines[member.line].name === agent)?.stop ?? station;
}

function describe(station: Station, layout: NetworkMapLayout, count: { runs: number; stopped: number }): string {
  const agents = station.members.map((member) => layout.lines[member.line].name).join(", ");
  return `${stepLabel(station.name)}, ${count.stopped} stopped of ${count.runs} runs. Used by ${agents}.`;
}

const press = (action: () => void) => ({
  onClick: action,
  onKeyDown: (event: KeyboardEvent) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    action();
  },
});

/** Agents as lines, steps as stations, and a red station where runs stop. */
export function NetworkMap({
  layout,
  scope,
  counts,
  trains = [],
  onAgent,
  onStep,
}: {
  layout: NetworkMapLayout;
  scope: Scope;
  /** Runs and failures of each agent drawn. */
  counts: Record<string, { runs: number; failed: number }>;
  trains?: Train[];
  onAgent: (name: string) => void;
  onStep: (station: Station) => void;
}) {
  const viewport = useRef<HTMLDivElement>(null);
  const focus = layout.stations.find((station) => station.name === scope.step) ?? [...layout.stations].sort((a, b) => b.stopped - a.stopped)[0];
  const focusX = focus?.x ?? 0;

  // On a narrow screen, bring the selected or worst station into view.
  useEffect(() => {
    const element = viewport.current;
    if (!element || element.scrollWidth <= element.clientWidth) return;
    element.scrollLeft = (focusX / layout.width) * element.scrollWidth - element.clientWidth / 2;
  }, [focusX, layout.width]);

  const stepLines = new Set(
    layout.stations.filter((station) => station.name === scope.step).flatMap((station) => station.members.map((member) => member.line)),
  );
  const lineOn = (index: number) => (scope.agent ? layout.lines[index].name === scope.agent : !scope.step || stepLines.has(index));
  const fade = (on: boolean) => cn("transition-opacity duration-300", !on && "opacity-20");

  const moving = trains.flatMap((train) => {
    const line = layout.lines.find((item) => item.name === train.agent);
    if (!line) return [];
    const station = layout.stations.find((item) => item.name === train.stoppedAt && line.routeTo[item.key]);
    if (train.stoppedAt && !station) return [];
    return [{ id: train.id, path: station ? line.routeTo[station.key] : line.path, station, on: lineOn(layout.lines.indexOf(line)) }];
  });
  const alerted = new Set(moving.map((train) => train.station?.key));

  return (
    <div ref={viewport} className="grid h-full overflow-auto">
      <svg
        viewBox={`0 0 ${layout.width} ${layout.height}`}
        role="group"
        aria-label={`Map of ${layout.lines.length} agents and ${layout.stations.length} steps`}
        className="m-auto block h-auto w-full xl:h-full"
        style={{
          minWidth: layout.width * 0.8,
          minHeight: layout.height * 0.8,
          maxWidth: layout.width * 1.35,
          maxHeight: layout.height * 1.35,
        }}
      >
        {layout.lines.map((line, index) => (
          <path
            key={line.name}
            d={line.path}
            fill="none"
            stroke={line.color}
            strokeWidth={11}
            strokeLinejoin="round"
            onClick={() => onAgent(line.name)}
            className={cn("cursor-pointer", fade(lineOn(index)))}
          />
        ))}
        {layout.lines.map((line, index) => {
          const count = counts[line.name];
          const label = line.label === line.name ? line.name : `${line.label} ${line.name}`;
          return (
            <g key={line.name} className={fade(lineOn(index))}>
              <rect x={line.end - 5} y={line.y - 15} width={10} height={30} fill={line.color} />
              <text x={line.end + 14} y={line.y + 5} className="fill-ink-500 text-[14px]">
                Done
              </text>
              <g
                role="button"
                tabIndex={0}
                aria-pressed={scope.agent === line.name}
                aria-label={`${label}, ${count?.failed ?? 0} failed of ${count?.runs ?? 0} runs`}
                className="group cursor-pointer outline-none"
                {...press(() => onAgent(line.name))}
              >
                <title>{line.name}</title>
                <rect
                  x={2}
                  y={line.y - 18}
                  width={line.plateWidth - 2}
                  height={36}
                  fill={line.color}
                  strokeWidth={3}
                  className={cn(
                    "group-hover:stroke-ink-900 group-focus-visible:stroke-ink-900",
                    scope.agent === line.name ? "stroke-ink-900" : "stroke-transparent",
                  )}
                />
                <text x={line.plateWidth / 2} y={line.y + 5} textAnchor="middle" fill={line.textColor} className="text-[15px] font-bold">
                  {line.label}
                </text>
              </g>
            </g>
          );
        })}
        {moving.map((train) => (
          <circle
            key={train.id}
            r={7}
            strokeWidth={4}
            style={{ offsetPath: `path("${train.path}")` }}
            className={cn("train pointer-events-none fill-white", !train.on && "hidden", train.station ? "stroke-danger-600" : "stroke-ink-900")}
          />
        ))}
        {layout.stations.map((station) => {
          const half = station.span / 2 + 17;
          const shared = station.members.length > 1;
          const count = countsFor(station, layout, scope.agent);
          const broken = count.stopped > 0;
          const active = station.name === scope.step;
          const name = stepLabel(station.name);
          const shape = {
            x: station.x - (shared ? 14 : 12),
            y: station.y - (shared ? half - 2 : 12),
            width: shared ? 28 : 24,
            height: shared ? half * 2 - 4 : 24,
            rx: shared ? 14 : 12,
          };
          return (
            <g
              key={station.key}
              role="button"
              tabIndex={0}
              aria-pressed={active}
              aria-label={describe(station, layout, count)}
              className={cn("group cursor-pointer outline-none", fade(active || station.members.some((member) => lineOn(member.line))))}
              {...press(() => onStep(station))}
            >
              <rect
                x={station.x - 34}
                y={station.y - half - 6}
                width={68}
                height={half * 2 + 12}
                className={cn(
                  "stroke-2 group-focus-visible:stroke-ink-900",
                  active ? "fill-ink-900/15" : "fill-transparent group-hover:fill-ink-900/10",
                )}
              />
              {alerted.has(station.key) && <rect {...shape} strokeWidth={5} className="station-alert fill-none stroke-danger-600" />}
              <rect {...shape} fill="#fff" strokeWidth={6} className={broken ? "stroke-danger-600" : "stroke-ink-900"} />
              {broken && (
                <path d={`M${station.x - 4.5} ${station.y - 4.5}l9 9m0-9l-9 9`} strokeWidth={3.5} className="stroke-danger-600" />
              )}
              <text
                x={station.x}
                y={station.y - half - 13}
                textAnchor="middle"
                paintOrder="stroke"
                strokeWidth={5}
                className={cn("fill-ink-900 stroke-surface-subtle text-[16px]", shared || broken ? "font-bold" : "font-semibold")}
              >
                {name.length > 22 ? `${name.slice(0, 21)}…` : name}
              </text>{" "}
              {broken && (
                <text
                  x={station.x}
                  y={station.y + half + 21}
                  textAnchor="middle"
                  paintOrder="stroke"
                  strokeWidth={5}
                  className="fill-danger-700 stroke-surface-subtle text-[15px] font-bold"
                >
                  {count.stopped} stopped
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}
