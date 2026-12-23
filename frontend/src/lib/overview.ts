import { fmtMoney, fmtPct } from "./format";

export type Period = "24h" | "7d" | "30d";

export const periodLabels: Record<Period, string> = {
  "24h": "24 hours",
  "7d": "7 days",
  "30d": "30 days",
};

export type WindowStats = {
  traces: number;
  completed: number;
  failed: number;
  success_rate: number | null;
  latency_p50_ms: number | null;
  latency_p95_ms: number | null;
  cost_usd: number;
  tokens: number;
};

export type Overview = {
  bucket_hours: number;
  current: WindowStats;
  previous: WindowStats;
  series: { start: string; completed: number; failed: number; latency_p95_ms: number | null; cost_usd: number }[];
  agents: {
    agent_name: string;
    traces: number;
    failed: number;
    success_rate: number | null;
    previous_success_rate: number | null;
    latency_p95_ms: number | null;
    last_failed_trace_id: string | null;
    last_failed_at: string | null;
  }[];
  failure_counts: Record<string, number>;
  models: { model: string; calls: number; cost_usd: number }[];
};

export type SLOStatus = {
  slo_id: string;
  name: string;
  agent_name: string | null;
  objective: number;
  window_days: number;
  status: string;
  meets_objective: boolean;
  success_rate: number | null;
  breaches: string[];
};

export type BudgetStatus = {
  budget_id: string;
  name: string;
  period: string;
  limit_usd: number;
  spend_usd: number;
  utilization: number;
  alert_threshold: number;
  hard_stop: boolean;
};

export type LimitAlert = { id: string; title: string; detail: string };

/** Objectives that are missed and budgets past their alert threshold. */
export function limitAlerts(slos: SLOStatus[], budgets: BudgetStatus[]): LimitAlert[] {
  const missed = slos
    .filter((slo) => !slo.meets_objective && slo.success_rate !== null)
    .map((slo) => ({
      id: slo.slo_id,
      title: `Objective missed: ${slo.name}`,
      detail: `${fmtPct(slo.success_rate)} success over ${slo.window_days} days, for a target of ${fmtPct(slo.objective)}.`,
    }));
  const spent = budgets
    .filter((budget) => budget.utilization >= budget.alert_threshold)
    .map((budget) => {
      const exceeded = budget.utilization >= 1;
      return {
        id: budget.budget_id,
        title: `${exceeded ? "Budget exceeded" : "Budget almost used"}: ${budget.name}`,
        detail: `${fmtMoney(budget.spend_usd, 2)} spent of ${fmtMoney(budget.limit_usd, 2)} (${budget.period})${
          exceeded && budget.hard_stop ? ". Routing is blocked." : "."
        }`,
      };
    });
  return [...missed, ...spent];
}

export type Change = { text: string; direction: "up" | "down" | "flat" };

/** Change against the previous window. Null when either side has no data. */
export function change(current: number | null, previous: number | null, unit: "percent" | "points"): Change | null {
  if (current === null || previous === null) return null;
  if (unit === "percent" && previous === 0) return null;
  const delta = unit === "points" ? (current - previous) * 100 : ((current - previous) / previous) * 100;
  const rounded = Math.round(delta * 10) / 10;
  const direction = rounded > 0 ? "up" : rounded < 0 ? "down" : "flat";
  const size = Math.abs(rounded).toFixed(unit === "points" ? 1 : 0);
  return { direction, text: direction === "flat" ? "No change" : `${size}${unit === "points" ? " pts" : "%"}` };
}
