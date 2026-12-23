import { fmtMoney, fmtPct, relTime } from "./format";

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

export type AttentionItem = {
  id: string;
  tone: "danger" | "warning";
  title: string;
  detail: string;
  to: string;
  action: string;
};

/** Share of failed runs from which an agent needs attention. */
export const FAILURE_ALERT = 0.05;

/** What is wrong, since when, and where to look. Broken limits come before failing agents. */
export function attentionItems(
  overview: Overview,
  slos: SLOStatus[],
  budgets: BudgetStatus[],
  period: Period,
): AttentionItem[] {
  const items: AttentionItem[] = [];
  for (const slo of slos) {
    if (slo.meets_objective || slo.success_rate === null) continue;
    items.push({
      id: slo.slo_id,
      tone: "danger",
      title: `Objective missed: ${slo.name}`,
      detail: `${fmtPct(slo.success_rate)} success over ${slo.window_days} days, for a target of ${fmtPct(slo.objective)}.`,
      to: "/governance",
      action: "View objective",
    });
  }
  for (const budget of budgets) {
    if (budget.utilization < budget.alert_threshold) continue;
    const exceeded = budget.utilization >= 1;
    items.push({
      id: budget.budget_id,
      tone: exceeded ? "danger" : "warning",
      title: `${exceeded ? "Budget exceeded" : "Budget almost used"}: ${budget.name}`,
      detail: `${fmtMoney(budget.spend_usd, 2)} spent of ${fmtMoney(budget.limit_usd, 2)} (${budget.period})${
        exceeded && budget.hard_stop ? ". Routing is blocked." : "."
      }`,
      to: "/governance",
      action: "View budget",
    });
  }
  for (const agent of overview.agents) {
    if (agent.success_rate === null) continue;
    const rate = 1 - agent.success_rate;
    if (rate < FAILURE_ALERT) continue;
    const before = agent.previous_success_rate === null ? null : 1 - agent.previous_success_rate;
    const change =
      before === null || Math.abs(rate - before) < 0.005
        ? ""
        : `, ${rate > before ? "up" : "down"} from ${fmtPct(before, 0)} in the previous ${periodLabels[period]}`;
    items.push({
      id: agent.agent_name,
      tone: before !== null && rate > before ? "danger" : "warning",
      title: `${agent.agent_name}: ${agent.failed} of ${agent.traces} runs failed`,
      detail: `${fmtPct(rate, 0)} failure rate${change}. Last failure ${relTime(agent.last_failed_at)}.`,
      to: agent.last_failed_trace_id ? `/traces?trace=${agent.last_failed_trace_id}` : "/failures",
      action: "Open last failure",
    });
  }
  return items;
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
