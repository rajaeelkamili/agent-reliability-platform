import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { layoutNetwork } from "../lib/network";
import { NetworkMap } from "./NetworkMap";
import { RunJourney } from "./RunJourney";

const stop = (name: string, stopped: number) => ({ name, runs: 10, stopped, latency_p95_ms: 5, last_stopped_trace_id: null });

it("describes each station and selects it from the keyboard", async () => {
  const layout = layoutNetwork([
    { agent_name: "support", runs: 10, failed: 3, unlocated: 0, hidden_stops: 0, stops: [stop("plan", 0), stop("query_db", 3)] },
    { agent_name: "report", runs: 10, failed: 0, unlocated: 0, hidden_stops: 0, stops: [stop("query_db", 0)] },
  ]);
  const onSelect = vi.fn();
  render(<NetworkMap layout={layout} selected="query_db" onSelect={onSelect} />);

  const broken = screen.getByRole("button", { name: "Query db, 3 stopped of 20 runs. Used by support, report." });
  expect(broken).toHaveAttribute("aria-pressed", "true");
  screen.getByRole("button", { name: /^Plan,/ }).focus();
  await userEvent.keyboard("{Enter}");
  expect(onSelect).toHaveBeenCalledWith("plan");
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
