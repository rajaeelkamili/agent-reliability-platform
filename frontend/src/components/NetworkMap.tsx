import { useEffect, useRef, type KeyboardEvent } from "react";
import { stepLabel, type NetworkMapLayout, type Station } from "../lib/network";
import { cn } from "./ui";

function describe(station: Station, layout: NetworkMapLayout): string {
  const agents = station.members.map((member) => layout.lines[member.line].name).join(", ");
  return `${stepLabel(station.name)}, ${station.stopped} stopped of ${station.runs} runs. Used by ${agents}.`;
}

/** Agents as lines, steps as stations, and a red station where runs stop. */
export function NetworkMap({
  layout,
  selected,
  onSelect,
}: {
  layout: NetworkMapLayout;
  selected: string | undefined;
  onSelect: (key: string) => void;
}) {
  const viewport = useRef<HTMLDivElement>(null);
  const focusX = layout.stations.find((station) => station.key === selected)?.x ?? 0;

  // On a narrow screen, start with the selected station in view.
  useEffect(() => {
    const element = viewport.current;
    if (!element || element.scrollWidth <= element.clientWidth) return;
    element.scrollLeft = (focusX / layout.width) * element.scrollWidth - element.clientWidth / 2;
  }, [focusX, layout.width]);

  return (
    <div ref={viewport} className="overflow-x-auto">
      <svg
        viewBox={`0 0 ${layout.width} ${layout.height}`}
        role="group"
        aria-label={`Map of ${layout.lines.length} agents and ${layout.stations.length} steps`}
        className="block h-auto w-full"
        style={{ minWidth: layout.width * 0.84, maxWidth: layout.width * 1.3 }}
      >
        {layout.lines.map((line) => (
          <path key={line.name} d={line.path} fill="none" stroke={line.color} strokeWidth={11} strokeLinejoin="round" />
        ))}
        {layout.lines.map((line) => (
          <g key={line.name}>
            <title>{line.name}</title>
            <rect x={line.end - 5} y={line.y - 15} width={10} height={30} fill={line.color} />
            <text x={line.end + 14} y={line.y + 5} className="fill-ink-500 text-[14px]">
              Done
            </text>
            <rect x={0} y={line.y - 18} width={line.plateWidth} height={36} fill={line.color} />
            <text x={line.plateWidth / 2} y={line.y + 5} textAnchor="middle" fill={line.textColor} className="text-[15px] font-bold">
              {line.label}
            </text>
          </g>
        ))}
        {layout.stations.map((station) => {
          const half = station.span / 2 + 17;
          const shared = station.members.length > 1;
          const broken = station.stopped > 0;
          const name = stepLabel(station.name);
          return (
            <g
              key={station.key}
              role="button"
              tabIndex={0}
              aria-pressed={station.key === selected}
              aria-label={describe(station, layout)}
              onClick={() => onSelect(station.key)}
              onKeyDown={(event: KeyboardEvent) => {
                if (event.key !== "Enter" && event.key !== " ") return;
                event.preventDefault();
                onSelect(station.key);
              }}
              className="group cursor-pointer outline-none"
            >
              <rect
                x={station.x - 34}
                y={station.y - half - 6}
                width={68}
                height={half * 2 + 12}
                className={cn(
                  "stroke-2 group-focus-visible:stroke-ink-900",
                  station.key === selected ? "fill-ink-900/15" : "fill-transparent group-hover:fill-ink-900/10",
                )}
              />
              <rect
                x={station.x - (shared ? 14 : 12)}
                y={station.y - (shared ? half - 2 : 12)}
                width={shared ? 28 : 24}
                height={shared ? half * 2 - 4 : 24}
                rx={shared ? 14 : 12}
                fill="#fff"
                strokeWidth={6}
                className={broken ? "stroke-danger-600" : "stroke-ink-900"}
              />
              {broken && (
                <path
                  d={`M${station.x - 4.5} ${station.y - 4.5}l9 9m0-9l-9 9`}
                  strokeWidth={3.5}
                  className="stroke-danger-600"
                />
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
                  {station.stopped} stopped
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}
