import { expect, it } from "vitest";
import { attentionItems, change, type Overview } from "./overview";

const stats = { traces: 10, completed: 8, failed: 2, success_rate: 0.8, latency_p50_ms: 1, latency_p95_ms: 2, cost_usd: 0, tokens: 0 };
const overview: Overview = {
  bucket_hours: 1,
  current: stats,
  previous: stats,
  series: [],
  agents: [
    { agent_name: "support", traces: 10, failed: 2, success_rate: 0.8, previous_success_rate: 0.95, last_failed_trace_id: "t1", last_failed_at: new Date().toISOString() },
    { agent_name: "one-off", traces: 45, failed: 1, success_rate: 0.978, previous_success_rate: 1, last_failed_trace_id: "t2", last_failed_at: null },
    { agent_name: "healthy", traces: 5, failed: 0, success_rate: 1, previous_success_rate: 1, last_failed_trace_id: null, last_failed_at: null },
  ],
  failure_counts: {},
  models: [],
};
const slo = { slo_id: "s", name: "Uptime", agent_name: null, objective: 0.99, window_days: 7, status: "breached", meets_objective: false, success_rate: 0.9, breaches: [] };
const budget = { budget_id: "b", name: "Monthly", period: "monthly", limit_usd: 10, spend_usd: 11, utilization: 1.1, alert_threshold: 0.8, hard_stop: true };

it("lists broken limits first, then failing agents with a link to the last failure", () => {
  const items = attentionItems(overview, [slo], [budget], "24h");
  expect(items.map((item) => item.title)).toEqual([
    "Objective missed: Uptime",
    "Budget exceeded: Monthly",
    "support: 2 of 10 runs failed",
  ]);
  expect(items[1].detail).toContain("Routing is blocked");
  expect(items[2].detail).toContain("20% failure rate, up from 5% in the previous 24 hours");
  expect(items[2].to).toBe("/traces?trace=t1");
});

it("ignores objectives without data and budgets below their alert", () => {
  const quiet = { ...overview, agents: [] };
  expect(attentionItems(quiet, [{ ...slo, success_rate: null }], [{ ...budget, utilization: 0.5 }], "24h")).toEqual([]);
});

it("reports change only when both windows have data", () => {
  expect(change(0.8, 0.95, "points")).toEqual({ text: "15.0 pts", direction: "down" });
  expect(change(150, 100, "percent")).toEqual({ text: "50%", direction: "up" });
  expect(change(5, 0, "percent")).toBeNull();
  expect(change(null, 1, "percent")).toBeNull();
});
