import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { layoutNetwork } from "../lib/network";
import { NetworkMap } from "./NetworkMap";
import { RunJourney } from "./RunJourney";

const stop = (name: string, stopped: number) => ({
  name, runs: 10, stopped, latency_p95_ms: 5, last_stopped_trace_id: null, runs_by_bucket: [10], stopped_by_bucket: [stopped],
});
const agent = (agent_name: string, failed: number, stops: ReturnType<typeof stop>[]) => ({
  agent_name, runs: 10, failed, unlocated: 0, hidden_stops: 0, stops, runs_by_bucket: [10], failed_by_bucket: [failed],
});

it("selects stations and agents from the keyboard, and shows where a new run stopped", async () => {
  const lines = [agent("support", 3, [stop("plan", 0), stop("query_db", 3)]), agent("report", 0, [stop("query_db", 0)])];
  const onStep = vi.fn();
  const onAgent = vi.fn();
  const { container } = render(
    <NetworkMap
      layout={layoutNetwork(lines)}
      scope={{ agent: null, step: "query_db" }}
      counts={Object.fromEntries(lines.map((line) => [line.agent_name, line]))}
      trains={[
        { id: "1", agent: "support", stoppedAt: "query_db" },
        { id: "2", agent: "report", stoppedAt: null },
        { id: "3", agent: "not drawn", stoppedAt: null },
      ]}
      onStep={onStep}
      onAgent={onAgent}
    />,
  );

  const broken = screen.getByRole("button", { name: "Query db, 3 stopped of 20 runs. Used by support, report." });
  expect(broken).toHaveAttribute("aria-pressed", "true");
  screen.getByRole("button", { name: /^Plan,/ }).focus();
  await userEvent.keyboard("{Enter}");
  expect(onStep).toHaveBeenCalledWith(expect.objectContaining({ name: "plan" }));
  screen.getByRole("button", { name: "support, 3 failed of 10 runs" }).focus();
  await userEvent.keyboard(" ");
  expect(onAgent).toHaveBeenCalledWith("support");
  expect(container.querySelectorAll(".train")).toHaveLength(2);
  expect(container.querySelectorAll(".station-alert")).toHaveLength(1);
});

it("draws a run in order and leaves out spans that only wrap steps", () => {
  const span = (id: string, kind: string, second: number, status = "ok") => ({
    id, name: id, kind, status, latency_ms: 20, started_at: `2026-01-01T00:00:0${second}Z`,
  });
  render(
    <RunJourney
      spans={[span("query", "tool", 2, "error"), span("root", "agent", 0), span("plan", "llm", 1)]}
      status="failed"
      selected={null}
      onSelect={() => {}}
    />,
  );
  expect(screen.getAllByRole("listitem").map((item) => item.textContent)).toEqual(["Plan20 ms", "Query×Failed after 20 ms"]);
});
