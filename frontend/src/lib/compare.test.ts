import { describe, expect, it } from "vitest";
import { buildRows, placeLabels, verdict, type BenchResult } from "./compare";

const result = (id: string, score: number, low: number, high: number, extra: Partial<BenchResult> = {}): BenchResult => ({
  id,
  model_id: id,
  score_mean: score,
  score_ci95_low: low,
  score_ci95_high: high,
  latency_ms_p50: 100,
  latency_ms_p95: 200,
  cost_usd: 0.1,
  samples: 50,
  trials: 2,
  errors: 0,
  simulation: false,
  ...extra,
});
const rows = (...results: BenchResult[]) => buildRows(results, (id) => id);

describe("buildRows", () => {
  it("sorts by score and prices only the answers that succeeded", () => {
    const [first, second] = rows(result("a", 0.5, 0.4, 0.6), result("b", 0.9, 0.8, 1, { errors: 50 }));
    expect(first.id).toBe("b");
    expect(first.costPer1k).toBeCloseTo(2);
    expect(second.costPer1k).toBeCloseTo(1);
  });

  it("leaves out a model whose calls all failed", () => {
    expect(rows(result("a", 0, 0, 0, { errors: 100 }))).toEqual([]);
  });
});

describe("verdict", () => {
  it("names a winner only when its interval is above the others", () => {
    expect(verdict(rows(result("a", 0.9, 0.85, 0.95), result("b", 0.6, 0.5, 0.7))).title).toBe("a scores highest");
  });

  it("points to the cheapest model when intervals overlap", () => {
    const summary = verdict(rows(result("a", 0.9, 0.8, 1), result("b", 0.85, 0.7, 0.95, { cost_usd: 0.01 })));
    expect(summary.title).toBe("No clear winner");
    expect(summary.detail).toContain("b costs least");
  });

  it("does not rank simulated answers", () => {
    const summary = verdict(rows(result("a", 1, 1, 1, { simulation: true }), result("b", 0, 0, 0)));
    expect(summary.title).toBe("This run cannot rank models");
  });

  it("warns when a lead rests on few questions", () => {
    const summary = verdict(rows(result("a", 1, 1, 1, { samples: 4 }), result("b", 0, 0, 0, { samples: 4 })));
    expect(summary.tone).toBe("warning");
  });
});

it("never places a label over another point", () => {
  const bounds = { left: 0, right: 400, top: 0, bottom: 300 };
  const placed = placeLabels(
    [
      { id: "a", name: "model-a", x: 200, y: 100 },
      { id: "b", name: "model-b", x: 215, y: 100 },
    ],
    bounds,
  );
  expect(placed).toEqual([
    { id: "a", x: 188, y: 104, anchor: "end" },
    { id: "b", x: 227, y: 104, anchor: "start" },
  ]);

  const crowded = [90, 100, 110].map((y, index) => ({ id: `${index}`, name: "model-name", x: 15, y }));
  const labels = placeLabels(crowded, bounds);
  expect(labels).toHaveLength(3);
  expect(labels.some((label) => label.leader)).toBe(true);
});
