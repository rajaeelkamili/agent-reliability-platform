import { periodLabels, type Period } from "./overview";

export type NetworkStop = {
  name: string;
  runs: number;
  stopped: number;
  latency_p95_ms: number | null;
  last_stopped_trace_id: string | null;
};

export type NetworkLine = {
  agent_name: string;
  runs: number;
  failed: number;
  unlocated: number;
  hidden_stops: number;
  stops: NetworkStop[];
};

export type Network = { lines: NetworkLine[] };

type Member = { line: number; stop: NetworkStop };

export type Station = {
  key: string;
  name: string;
  x: number;
  y: number;
  /** Height between the first and last line that stop here. */
  span: number;
  members: Member[];
  runs: number;
  stopped: number;
};

export type NetworkMapLayout = {
  width: number;
  height: number;
  lines: { name: string; label: string; color: string; textColor: string; y: number; plateWidth: number; path: string; end: number }[];
  stations: Station[];
};

/** Share of runs from which a step or an agent counts as failing. */
export const FAILURE_ALERT = 0.05;
export const MAX_LINES = 8;

// Red is reserved for failures.
const COLORS: [string, string][] = [
  ["#0a6fb4", "#ffffff"],
  ["#c98a00", "#14213b"],
  ["#27804f", "#ffffff"],
  ["#8a4fc0", "#ffffff"],
  ["#00809a", "#ffffff"],
  ["#a85a1c", "#ffffff"],
  ["#b5488f", "#ffffff"],
  ["#4f5bd5", "#ffffff"],
];

const ROW = 122;
const TOP = 78;
const COLUMN = 196;
const TRACK = 14;

/** "query_database" becomes "Query database". */
export function stepLabel(name: string): string {
  const words = name.replace(/[_\-.]+/g, " ").trim();
  return words ? words[0].toUpperCase() + words.slice(1) : name;
}

const shorten = (text: string, max: number) => (text.length > max ? `${text.slice(0, max - 1)}…` : text);

/** Colour follows the agent's name among those present, not its rank, so sorting never repaints it. */
export function lineColors(names: string[]): Map<string, [string, string]> {
  return new Map([...names].sort().map((name, index) => [name, COLORS[index % COLORS.length]]));
}

/**
 * Lay agents out as lines and their steps as stations. A step used by several agents becomes one
 * shared station, unless agents use it in a contradictory order; it is then drawn once per agent.
 */
export function layoutNetwork(network: NetworkLine[]): NetworkMapLayout {
  const lines = network.slice(0, MAX_LINES);
  const colors = lineColors(lines.map((line) => line.agent_name));
  const next = new Map<string, Set<string>>();
  const members = new Map<string, Member[]>();
  const routes: string[][] = [];

  const reaches = (from: string, to: string, seen = new Set<string>()): boolean => {
    if (from === to) return true;
    if (seen.has(from)) return false;
    seen.add(from);
    return [...(next.get(from) ?? [])].some((step) => reaches(step, to, seen));
  };

  lines.forEach((line, index) => {
    const route: string[] = [];
    for (const stop of line.stops) {
      const previous = route.at(-1);
      let key = stop.name;
      if (previous && reaches(key, previous)) key = `${stop.name}\u0000${index}`;
      if (previous) next.set(previous, (next.get(previous) ?? new Set()).add(key));
      members.set(key, [...(members.get(key) ?? []), { line: index, stop }]);
      route.push(key);
    }
    routes.push(route);
  });

  // Longest path from a start, so every line only ever moves right.
  const columns = new Map<string, number>();
  const column = (key: string): number => {
    const known = columns.get(key);
    if (known !== undefined) return known;
    const before = [...next].filter(([, targets]) => targets.has(key)).map(([source]) => column(source) + 1);
    const value = Math.max(0, ...before);
    columns.set(key, value);
    return value;
  };

  const labels = lines.map((line) => shorten(line.agent_name, 22));
  const plates = labels.map((label) => Math.round(label.length * 8.4 + 22));
  const plateEnd = Math.max(0, ...plates);
  const left = plateEnd + 140;
  const rowY = (index: number) => TOP + index * ROW;

  const stations = [...members].map(([key, group]): Station => {
    const row = group[Math.floor((group.length - 1) / 2)].line;
    return {
      key,
      name: group[0].stop.name,
      x: left + column(key) * COLUMN,
      y: rowY(row),
      span: (group.length - 1) * TRACK,
      members: group,
      runs: group.reduce((sum, member) => sum + member.stop.runs, 0),
      stopped: group.reduce((sum, member) => sum + member.stop.stopped, 0),
    };
  });
  const byKey = new Map(stations.map((station) => [station.key, station]));
  const end = Math.max(left, ...stations.map((station) => station.x)) + COLUMN * 0.72;

  return {
    width: end + 58,
    height: TOP + Math.max(0, lines.length - 1) * ROW + 74,
    stations,
    lines: lines.map((line, index) => {
      const own = rowY(index);
      // Start past the longest plate, so no line crosses another agent's name.
      const points: [number, number][] = [[plateEnd, own]];
      for (const key of routes[index]) {
        const station = byKey.get(key)!;
        const track = station.members.findIndex((member) => member.line === index);
        const from = points[points.length - 1];
        // Between distant stations, go back to the agent's own row: it holds no other agent's station.
        if (station.x - from[0] > COLUMN && from[1] !== own) points.push([from[0] + COLUMN, own]);
        const last = points[points.length - 1];
        const y = station.y - station.span / 2 + track * TRACK;
        if (station.x - last[0] > COLUMN && y !== own) points.push([station.x - COLUMN, own]);
        points.push([station.x, y]);
      }
      const from = points[points.length - 1];
      if (end - from[0] > COLUMN && from[1] !== own) points.push([from[0] + COLUMN, own]);
      points.push([end, own]);

      let path = `M${plates[index]} ${own}`;
      for (let i = 1; i < points.length; i++) {
        const [x0, y0] = points[i - 1];
        const [x1, y1] = points[i];
        if (y0 !== y1) {
          // Change track beside the shared station, leaving room there for its label.
          const run = Math.min(Math.abs(y1 - y0), x1 - x0 - 72);
          const start = y0 === own ? x1 - 56 - run : x0 + 56;
          path += `H${start}L${start + run} ${y1}`;
        }
        path += `H${x1}`;
      }
      const [color, textColor] = colors.get(line.agent_name)!;
      return { name: line.agent_name, label: labels[index], color, textColor, y: own, plateWidth: plates[index], path, end };
    }),
  };
}

export function worstStation(stations: Station[]): Station | undefined {
  return [...stations].sort((a, b) => b.stopped - a.stopped || b.runs - a.runs)[0];
}

const isFailing = (failed: number, runs: number) => runs > 0 && failed / runs >= FAILURE_ALERT;

/** The one sentence at the top of the console. */
export function headline(lines: NetworkLine[], stations: Station[], period: Period): string {
  const runs = lines.reduce((sum, line) => sum + line.runs, 0);
  const failed = lines.reduce((sum, line) => sum + line.failed, 0);
  if (runs === 0) return `No runs in the last ${periodLabels[period]}`;
  const failing = stations.filter((station) => isFailing(station.stopped, station.runs));
  const worst = worstStation(failing);
  if (worst) return `Runs are stopping at ${stepLabel(worst.name)}`;
  if (lines.some((line) => isFailing(line.failed, line.runs))) {
    return `${failed} of ${runs} runs failed`;
  }
  return failed ? `Running well, with ${failed} isolated ${failed === 1 ? "failure" : "failures"}` : "Every agent is running well";
}

export function lineStatus(failed: number, runs: number): { label: string; tone: "success" | "warning" | "danger" } {
  if (failed === 0) return { label: "Running well", tone: "success" };
  return isFailing(failed, runs) ? { label: "Failing", tone: "danger" } : { label: "Isolated failures", tone: "warning" };
}
