export type BenchResult = {
  id: string;
  model_id: string;
  score_mean: number | null;
  score_ci95_low: number | null;
  score_ci95_high: number | null;
  latency_ms_p50: number | null;
  latency_ms_p95: number | null;
  cost_usd: number;
  samples: number;
  trials: number;
  errors: number;
  simulation: boolean;
};

export type CompareRow = {
  id: string;
  name: string;
  score: number;
  low: number;
  high: number;
  costPer1k: number;
  p50: number | null;
  p95: number | null;
  samples: number;
  errors: number;
  simulated: boolean;
};

export type Verdict = { tone: "success" | "warning" | "neutral"; title: string; detail: string };

/** Rule of thumb: below this, intervals are too rough to rank close models. */
export const MIN_QUESTIONS = 30;

/** Rows with at least one answer, best score first. Models that only failed are left out. */
export function buildRows(results: BenchResult[], nameOf: (modelId: string) => string): CompareRow[] {
  return results
    .flatMap((result) => {
      const answers = result.samples * result.trials - result.errors;
      if (answers <= 0 || result.score_mean === null) return [];
      return [
        {
          id: result.model_id,
          name: nameOf(result.model_id),
          score: result.score_mean,
          low: result.score_ci95_low ?? result.score_mean,
          high: result.score_ci95_high ?? result.score_mean,
          costPer1k: (result.cost_usd / answers) * 1000,
          p50: result.latency_ms_p50,
          p95: result.latency_ms_p95,
          samples: result.samples,
          errors: result.errors,
          simulated: result.simulation,
        },
      ];
    })
    .sort((a, b) => b.score - a.score || a.costPer1k - b.costPer1k);
}

/** Say what the run supports, and no more than that. */
export function verdict(rows: CompareRow[]): Verdict {
  if (rows.length === 0) {
    return { tone: "neutral", title: "No scored answers", detail: "Every call in this run failed or had no reference answer." };
  }
  if (rows.some((row) => row.simulated)) {
    return {
      tone: "warning",
      title: "This run cannot rank models",
      detail: "Its answers came from the built-in simulator. Add a provider key and run it again to compare real models.",
    };
  }
  const [leader, ...others] = rows;
  if (others.length === 0) {
    return { tone: "neutral", title: "Only one model scored", detail: "Add another model to the benchmark to compare." };
  }
  const tied = others.filter((row) => row.high >= leader.low);
  if (tied.length > 0) {
    const cheapest = [leader, ...tied].reduce((best, row) => (row.costPer1k < best.costPer1k ? row : best));
    return {
      tone: "neutral",
      title: "No clear winner",
      detail: `${leader.name} has the highest score, but its interval overlaps with ${
        tied.length === 1 ? tied[0].name : `${tied.length} other models`
      }. Among them, ${cheapest.name} costs least.`,
    };
  }
  if (leader.samples < MIN_QUESTIONS) {
    return {
      tone: "warning",
      title: `${leader.name} leads, on too few questions`,
      detail: `Its interval is above the others, but ${leader.samples} questions are not enough to rely on it.`,
    };
  }
  return {
    tone: "success",
    title: `${leader.name} scores highest`,
    detail: "Its 95% interval is above every other model's interval on these questions.",
  };
}

export type PlacedLabel = { id: string; x: number; y: number; anchor: "start" | "end"; leader?: { x1: number; y1: number; x2: number; y2: number } };

/** Place each label beside its point, or further away with a leader line, without covering points or labels. */
export function placeLabels(
  points: { id: string; name: string; x: number; y: number }[],
  bounds: { left: number; right: number; top: number; bottom: number },
): PlacedLabel[] {
  const height = 14;
  type Box = { x0: number; x1: number; y0: number; y1: number };
  const boxes: Box[] = points.map((p) => ({ x0: p.x - 7, x1: p.x + 7, y0: p.y - 7, y1: p.y + 7 }));
  const clear = (box: Box) =>
    box.x0 >= bounds.left &&
    box.x1 <= bounds.right &&
    box.y0 >= bounds.top &&
    box.y1 <= bounds.bottom &&
    boxes.every((other) => box.x1 < other.x0 || box.x0 > other.x1 || box.y1 < other.y0 || box.y0 > other.y1);

  return points.flatMap((point) => {
    const width = point.name.length * 6.8;
    const options = [0, -20, 20, -38, 38, -56, 56].flatMap((shift) =>
      (["start", "end"] as const).map((anchor) => {
        const side = anchor === "start" ? 1 : -1;
        const x = point.x + side * (shift === 0 ? 12 : 22);
        const y = point.y + shift;
        return {
          id: point.id,
          x,
          y: y + 4,
          anchor,
          leader: shift === 0 ? undefined : { x1: point.x + side * 6, y1: point.y + Math.sign(shift) * 4, x2: x - side * 3, y2: y },
          box: { x0: Math.min(x, x + side * width), x1: Math.max(x, x + side * width), y0: y - height / 2, y1: y + height / 2 },
        };
      }),
    );
    const chosen = options.find((option) => clear(option.box));
    if (!chosen) return [];
    boxes.push(chosen.box);
    const { box: _box, ...label } = chosen;
    return [label];
  });
}
