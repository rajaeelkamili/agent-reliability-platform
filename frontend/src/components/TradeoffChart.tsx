import { useEffect, useRef, useState } from "react";
import { placeLabels, type CompareRow } from "../lib/compare";
import { fmtMoney, fmtPct } from "../lib/format";

const HEIGHT = 340;
const PLOT = { left: 48, right: 20, top: 16, bottom: 52 };

function niceMax(value: number): number {
  if (value <= 0) return 1;
  const power = 10 ** Math.floor(Math.log10(value));
  const step = [1, 1.2, 1.6, 2, 3, 4, 5, 6, 8, 10].find((candidate) => candidate * power >= value) ?? 10;
  return step * power;
}

export function costLabel(value: number): string {
  return value === 0 || value >= 0.1 ? fmtMoney(value, 2) : fmtMoney(value, 4);
}

/** Score against cost for one benchmark run, with the 95% interval of each score. */
export function TradeoffChart({ rows }: { rows: CompareRow[] }) {
  const container = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(640);
  const [active, setActive] = useState<string | null>(null);

  useEffect(() => {
    const element = container.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(280, entry.contentRect.width)));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const maxCost = niceMax(Math.max(...rows.map((row) => row.costPer1k)) * 1.05);
  const right = width - PLOT.right;
  const bottom = HEIGHT - PLOT.bottom;
  const x = (cost: number) => PLOT.left + (cost / maxCost) * (right - PLOT.left);
  // Points encode position, not length, so the scale may start above zero.
  const base = Math.min(0.75, Math.floor(Math.min(...rows.map((row) => row.low)) * 4) / 4);
  const y = (score: number) => bottom - ((score - base) / (1 - base)) * (bottom - PLOT.top);
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((share) => base + share * (1 - base));
  const points = rows.map((row) => ({ id: row.id, name: row.name, x: x(row.costPer1k), y: y(row.score) }));
  const labels = placeLabels(points, { left: PLOT.left, right: width, top: 0, bottom });
  const hovered = rows.find((row) => row.id === active);

  return (
    <div ref={container} className="relative">
      <svg width={width} height={HEIGHT} role="group" aria-label="Score against cost, one point per model" className="block max-w-full">
        {ticks.map((tick) => (
          <g key={tick}>
            <line x1={PLOT.left} x2={right} y1={y(tick)} y2={y(tick)} className="stroke-surface-muted" />
            <text x={PLOT.left - 10} y={y(tick) + 4} textAnchor="end" className="tabular fill-ink-400 text-xs">
              {fmtPct(tick, Number.isInteger(tick * 100) ? 0 : 1)}
            </text>
          </g>
        ))}
        {[0, 0.5, 1].map((share) => (
          <text
            key={share}
            x={x(maxCost * share)}
            y={bottom + 20}
            textAnchor={share === 1 ? "end" : "middle"}
            className="tabular fill-ink-400 text-xs"
          >
            {costLabel(maxCost * share)}
          </text>
        ))}
        <text x={(PLOT.left + right) / 2} y={HEIGHT - 8} textAnchor="middle" className="fill-ink-500 text-xs font-medium">
          Cost per 1,000 answers
        </text>

        {rows.map((row) => (
          <line
            key={row.id}
            x1={x(row.costPer1k)}
            x2={x(row.costPer1k)}
            y1={y(row.high)}
            y2={y(row.low)}
            strokeWidth={2}
            className={active === row.id ? "stroke-accent-600" : "stroke-accent-300"}
          />
        ))}
        {rows.map((row) => (
          <g
            key={row.id}
            tabIndex={0}
            role="img"
            aria-label={`${row.name}: score ${fmtPct(row.score)}, 95% interval ${fmtPct(row.low)} to ${fmtPct(row.high)}, ${costLabel(row.costPer1k)} per 1,000 answers${row.simulated ? ", simulated" : ""}`}
            onMouseEnter={() => setActive(row.id)}
            onMouseLeave={() => setActive(null)}
            onFocus={() => setActive(row.id)}
            onBlur={() => setActive(null)}
            className="cursor-pointer outline-none"
          >
            <circle cx={x(row.costPer1k)} cy={y(row.score)} r={16} fill="transparent" />
            <circle
              cx={x(row.costPer1k)}
              cy={y(row.score)}
              r={active === row.id ? 7 : 6}
              strokeWidth={2}
              className={row.simulated ? "fill-white stroke-accent-600" : "fill-accent-600 stroke-white"}
            />
          </g>
        ))}
        {labels.map(
          (label) =>
            label.leader && (
              <line key={label.id} {...label.leader} className="pointer-events-none stroke-ink-300" />
            ),
        )}
        {labels.map((label) => (
          <text
            key={label.id}
            paintOrder="stroke"
            stroke="#fff"
            strokeWidth={4}
            strokeLinejoin="round"
            x={label.x}
            y={label.y}
            textAnchor={label.anchor}
            className="pointer-events-none fill-ink-700 text-xs font-medium"
          >
            {rows.find((row) => row.id === label.id)?.name}
          </text>
        ))}
      </svg>
      {hovered && (
        <div
          className="pointer-events-none absolute z-10 w-52 rounded-xl border border-line bg-white px-3 py-2 text-xs text-ink-600 shadow-lift"
          style={{
            left: Math.min(Math.max(0, x(hovered.costPer1k) - 104), Math.max(0, width - 208)),
            top: y(hovered.score) > HEIGHT / 2 ? y(hovered.score) - 96 : y(hovered.score) + 20,
          }}
        >
          <p className="font-semibold text-ink-900">{hovered.name}</p>
          <p className="tabular mt-1">Score {fmtPct(hovered.score)}</p>
          <p className="tabular">
            95% interval {fmtPct(hovered.low, 0)} to {fmtPct(hovered.high, 0)}
          </p>
          <p className="tabular">{costLabel(hovered.costPer1k)} per 1,000 answers</p>
        </div>
      )}
    </div>
  );
}
