import { describe, expect, it } from "vitest";
import { MAX_LINES, atTime, bucketEnd, headline, layoutNetwork, pickLines, scopeBuckets, stepLabel, type NetworkLine } from "./network";

const line = (agent_name: string, stops: (string | [string, number])[], runs = 20): NetworkLine => {
  const parsed = stops.map((stop) => (typeof stop === "string" ? ([stop, 0] as const) : stop));
  const failed = parsed.reduce((sum, [, stopped]) => sum + stopped, 0);
  return {
    agent_name,
    runs,
    failed,
    unlocated: 0,
    hidden_stops: 0,
    runs_by_bucket: [runs],
    failed_by_bucket: [failed],
    stops: parsed.map(([name, stopped]) => ({
      name,
      runs,
      stopped,
      latency_p95_ms: 10,
      last_stopped_trace_id: null,
      runs_by_bucket: [runs],
      stopped_by_bucket: [stopped],
    })),
  };
};
const station = (layout: ReturnType<typeof layoutNetwork>, name: string) => layout.stations.filter((item) => item.name === name);

describe("layoutNetwork", () => {
  it("draws a step used by several agents as one station", () => {
    const layout = layoutNetwork([line("a", ["plan", ["db", 6], "reply"]), line("b", ["search", ["db", 1]]), line("c", ["db"])]);
    const [db] = station(layout, "db");
    expect(station(layout, "db")).toHaveLength(1);
    expect(db).toMatchObject({ runs: 60, stopped: 7, span: 28 });
    expect(db.y).toBe(layout.lines[1].y);
    expect(db.x).toBeGreaterThan(station(layout, "plan")[0].x);
  });

  it("splits a station when agents use it in a contradictory order", () => {
    const layout = layoutNetwork([line("a", ["x", "y"]), line("b", ["y", "x"])]);
    expect(station(layout, "y")).toHaveLength(1);
    expect(station(layout, "x")).toHaveLength(2);
  });

  it("only moves right along every line", () => {
    const layout = layoutNetwork([line("a", ["s", "t", "u"]), line("b", ["t", "v", "u"]), line("c", ["v", "s"])]);
    for (const { path } of layout.lines) {
      const xs = [...path.matchAll(/[MHL]([\d.]+)/g)].map((match) => Number(match[1]));
      expect(xs).toEqual([...xs].sort((a, b) => a - b));
    }
  });

  it("never runs a line through a station its agent does not use", () => {
    const layout = layoutNetwork([
      line("support", ["classify", "db", "reply"]),
      line("research", ["search", "db", "rerank", "summarize"]),
      line("report", ["plan", "db", "draft", "email"]),
      line("triage", ["classify", "policy", "email"]),
      line("europe", ["search", "rerank"]),
    ]);
    layout.lines.forEach((drawn, index) => {
      const heightAt = (x: number) => {
        let [cx, cy] = [0, 0];
        for (const [, command, a, b] of drawn.path.matchAll(/([MHL])([\d.]+)(?: ([\d.]+))?/g)) {
          const [nx, ny] = [Number(a), command === "H" ? cy : Number(b)];
          if (command !== "M" && x >= cx && x <= nx) return cy + ((ny - cy) * (x - cx)) / (nx - cx);
          [cx, cy] = [nx, ny];
        }
        throw new Error(`no line at ${x}`);
      };
      for (const item of layout.stations) {
        const distance = Math.abs(heightAt(item.x) - item.y);
        if (item.members.some((member) => member.line === index)) expect(distance).toBeLessThanOrEqual(item.span / 2);
        else expect(distance).toBeGreaterThan(item.span / 2 + 20);
      }
    });
  });

  it("keeps an agent's colour when the order changes, and limits the number of lines", () => {
    const agents = Array.from({ length: MAX_LINES + 2 }, (_, index) => line(`agent-${index}`, ["step"]));
    expect(layoutNetwork(agents).lines).toHaveLength(MAX_LINES);
    const pair = [line("a", ["s"]), line("b", ["s"])];
    const color = (items: NetworkLine[]) => layoutNetwork(items).lines.find((item) => item.name === "a")?.color;
    expect(color(pair)).toBe(color([...pair].reverse()));
  });

  it("accepts agents without any recorded step", () => {
    expect(layoutNetwork([line("a", [])]).stations).toEqual([]);
    expect(layoutNetwork([]).lines).toEqual([]);
  });
});

describe("time and selection", () => {
  const base = line("a", ["plan", ["db", 3]], 10);
  const a: NetworkLine = {
    ...base,
    runs_by_bucket: [4, 6],
    failed_by_bucket: [0, 3],
    stops: [
      { ...base.stops[0], runs_by_bucket: [4, 6], stopped_by_bucket: [0, 0] },
      { ...base.stops[1], runs_by_bucket: [4, 6], stopped_by_bucket: [0, 3] },
    ],
  };
  const b: NetworkLine = { ...line("b", ["db"], 1), runs_by_bucket: [1, 0], failed_by_bucket: [0, 0] };
  b.stops[0].runs_by_bucket = [1, 0];
  b.stops[0].stopped_by_bucket = [0, 0];
  const network = { start: "2026-01-01T00:00:00Z", end: "2026-01-01T02:00:00Z", bucket_hours: 1, lines: [a, b] };

  it("shows a station before and after it broke", () => {
    expect(atTime([a], 0)[0]).toMatchObject({ runs: 4, failed: 0, unlocated: 0 });
    expect(atTime([a], 0)[0].stops[1].stopped).toBe(0);
    expect(atTime([a], 1)[0].stops[1]).toMatchObject({ runs: 10, stopped: 3 });
    expect(bucketEnd(network, 0).toISOString()).toBe("2026-01-01T01:00:00.000Z");
  });

  it("counts only the runs of the selection", () => {
    const pick = (agent: string | null, step: string | null) => scopeBuckets(network, { agent, step });
    expect(pick(null, null)).toEqual([{ runs: 5, stopped: 0 }, { runs: 6, stopped: 3 }]);
    expect(pick("b", null)).toEqual([{ runs: 1, stopped: 0 }, { runs: 0, stopped: 0 }]);
    expect(pick(null, "db")).toEqual([{ runs: 5, stopped: 0 }, { runs: 6, stopped: 3 }]);
    expect(pick("b", "plan")).toEqual([{ runs: 0, stopped: 0 }, { runs: 0, stopped: 0 }]);
  });

  it("keeps lines in place when their ranking changes, and always draws the selected agent", () => {
    const names = (lines: NetworkLine[]) => lines.map((item) => item.agent_name);
    expect(names(pickLines([b, a], ["a", "b"], null))).toEqual(["a", "b"]);
    const many = Array.from({ length: MAX_LINES + 1 }, (_, index) => line(`n${index}`, ["s"]));
    expect(names(pickLines(many, [], null))).not.toContain(`n${MAX_LINES}`);
    expect(names(pickLines(many, [], `n${MAX_LINES}`))).toContain(`n${MAX_LINES}`);
    expect(pickLines(many, [], `n${MAX_LINES}`)).toHaveLength(MAX_LINES);
  });

  it("ends the route of a stopped run at its station", () => {
    const [drawn] = layoutNetwork([a]).lines;
    const x = layoutNetwork([a]).stations.find((item) => item.name === "db")?.x;
    expect(drawn.routeTo.db.endsWith(`H${x}`)).toBe(true);
    expect(drawn.path.startsWith(drawn.routeTo.db)).toBe(true);
  });
});

describe("headline", () => {
  const say = (lines: NetworkLine[]) => headline(lines, layoutNetwork(lines).stations, "24h");

  it("names the step where runs stop", () => {
    expect(say([line("a", ["plan", ["query_database", 6]])])).toBe("Runs are stopping at Query database");
  });
  it("does not raise an alarm for one failure in many runs", () => {
    expect(say([line("a", [["db", 1]], 100)])).toBe("Running well, with 1 isolated failure");
  });
  it("counts failures whose step was not recorded", () => {
    expect(say([{ ...line("a", ["db"]), failed: 5, unlocated: 5 }])).toBe("5 of 20 runs failed");
  });
  it("covers quiet and empty periods", () => {
    expect(say([line("a", ["db"])])).toBe("Every agent is running well");
    expect(say([])).toBe("No runs in the last 24 hours");
  });
});

it("turns span names into readable labels", () => {
  expect(stepLabel("query_database")).toBe("Query database");
  expect(stepLabel("llm.call")).toBe("Llm call");
});
