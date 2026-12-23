import { expect, it } from "vitest";
import { change, limitAlerts } from "./overview";

const slo = { slo_id: "s", name: "Uptime", agent_name: null, objective: 0.99, window_days: 7, status: "breached", meets_objective: false, success_rate: 0.9, breaches: [] };
const budget = { budget_id: "b", name: "Monthly", period: "monthly", limit_usd: 10, spend_usd: 11, utilization: 1.1, alert_threshold: 0.8, hard_stop: true };

it("reports missed objectives, then budgets past their alert", () => {
  const alerts = limitAlerts([slo], [budget]);
  expect(alerts.map((alert) => alert.title)).toEqual(["Objective missed: Uptime", "Budget exceeded: Monthly"]);
  expect(alerts[1].detail).toContain("Routing is blocked");
});

it("ignores objectives without data and budgets below their alert", () => {
  expect(limitAlerts([{ ...slo, success_rate: null }], [{ ...budget, utilization: 0.5 }])).toEqual([]);
});

it("reports change only when both windows have data", () => {
  expect(change(0.8, 0.95, "points")).toEqual({ text: "15.0 pts", direction: "down" });
  expect(change(150, 100, "percent")).toEqual({ text: "50%", direction: "up" });
  expect(change(5, 0, "percent")).toBeNull();
  expect(change(null, 1, "percent")).toBeNull();
});
