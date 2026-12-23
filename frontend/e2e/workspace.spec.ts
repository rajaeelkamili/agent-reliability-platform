import AxeBuilder from "@axe-core/playwright";
import { expect, test, type APIRequestContext } from "@playwright/test";

import { API_KEY, useApiKey } from "./helpers";

async function sendRun(request: APIRequestContext, agent: string, failed: boolean) {
  const headers = { "X-API-Key": API_KEY };
  const start = Date.now() - 2_000;
  const at = (offset: number) => new Date(start + offset).toISOString();
  const trace = await request.post("/api/v1/traces", {
    headers,
    data: { agent_name: agent, status: failed ? "failed" : "completed", started_at: at(0), ended_at: at(900) },
  });
  expect(trace.ok(), await trace.text()).toBeTruthy();
  const { id } = await trace.json();
  for (const [index, name] of ["plan_work", "call_service"].entries()) {
    const broken = failed && index === 1;
    const span = await request.post("/api/v1/traces/spans", {
      headers,
      data: {
        trace_id: id,
        name,
        kind: "tool",
        status: broken ? "error" : "ok",
        error: broken ? "service timed out" : null,
        started_at: at(index * 300),
        ended_at: at(index * 300 + 200),
        latency_ms: 200,
        input: { attempt: 1 },
      },
    });
    expect(span.ok(), await span.text()).toBeTruthy();
  }
}

test("investigates a failure without leaving the map", async ({ page, request }) => {
  const agent = `e2e-map-${Date.now()}`;
  await sendRun(request, agent, true);
  await sendRun(request, agent, false);
  await useApiKey(page);
  await page.goto("/");

  // Selecting an agent, then a station, filters everything beside the map.
  await page.getByLabel("Agent", { exact: true }).selectOption(agent);
  const panel = page.getByRole("region", { name: "Selection" });
  await expect(panel.getByRole("heading", { name: agent })).toBeVisible();
  await expect(panel.getByText("1 of 2 runs failed.")).toBeVisible();
  await page.getByRole("button", { name: /^Call service, 1 stopped of 2 runs/ }).click();
  await expect(panel.getByText("1 of the 2 runs that reached this step stopped here.")).toBeVisible();
  await expect(panel.getByText("Stopped at Call service")).toHaveCount(1);
  await panel.getByLabel("Only runs that stopped here").uncheck();
  await expect(panel.getByText("Completed", { exact: true })).toBeVisible();

  // The run opens beside the map, at the step that failed.
  await panel.getByRole("button", { name: /Stopped at Call service/ }).click();
  await expect(panel.getByText("service timed out")).toBeVisible();
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);

  // An objective can be set from there, for this agent.
  await panel.getByRole("button", { name: "Set an objective" }).click();
  await expect(page.getByRole("dialog").getByLabel("Agent")).toHaveValue(agent);
  await page.getByRole("button", { name: "Create objective" }).click();
  await expect(panel.getByText("Objective created.")).toBeVisible();

  // The address holds the selection; Escape steps back one level at a time.
  await page.reload();
  await expect(panel.getByText("service timed out")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(panel.getByRole("heading", { name: "Call service" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(panel.getByRole("heading", { name: agent })).toBeVisible();
});

test("goes back in time, then follows new runs", async ({ page, request }) => {
  const agent = `e2e-live-${Date.now()}`;
  await sendRun(request, agent, false);
  await useApiKey(page);
  await page.goto(`/?agent=${agent}`);
  const panel = page.getByRole("region", { name: "Selection" });
  await expect(panel.getByText("0 of 1 runs failed.")).toBeVisible();

  // This agent did not exist one hour into the period.
  await page.getByLabel("Go back in time").focus();
  await page.keyboard.press("Home");
  await expect(page.getByText("Looking at the past")).toBeVisible();
  await expect(panel.getByText("0 of 0 runs failed.")).toBeVisible();
  await page.getByRole("button", { name: "Back to now" }).click();
  await expect(page.getByText("Following new runs")).toBeVisible();

  await sendRun(request, agent, true);
  await expect(panel.getByText("1 of 2 runs failed.")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole("button", { name: `${agent}, 1 failed of 2 runs` })).toBeVisible();
});
