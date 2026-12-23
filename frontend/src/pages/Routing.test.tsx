import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";

import Routing from "./Routing";
import { api } from "../lib/api";

vi.mock("../lib/api", () => ({
  api: vi.fn(),
  apiList: vi.fn(async () => []),
}));

const candidate = {
  eligible: true,
  reasons: [],
  estimated_cost_usd: 0.001,
  estimated_latency_ms: 350,
  score: 0.4,
};

it("shows whether each candidate was measured or estimated", async () => {
  const measured = {
    ...candidate,
    model: "model-a",
    model_id: "a",
    quality: 0.9,
    quality_source: "benchmark",
    latency_source: "benchmark_p50",
  };
  const unmeasured = {
    ...candidate,
    model: "model-b",
    model_id: "b",
    quality: null,
    quality_source: "unmeasured",
    latency_source: "tag_heuristic",
  };
  const decision = {
    id: "decision-1",
    task: "qa",
    constraints: {},
    chosen_model_id: "a",
    reason: "Selected model-a",
    estimated_cost_usd: 0.001,
    estimated_latency_ms: 350,
    policy_version: "routing-v2",
    evidence: { selected: measured, candidates: [measured, unmeasured], constraint_relaxation: "none" },
    created_at: "2026-01-01T00:00:00Z",
  };
  vi.mocked(api).mockImplementation(async (_path, init) =>
    init?.method === "POST" ? decision : { items: [], total: 0, limit: 10, offset: 0 },
  );

  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <Routing />
    </QueryClientProvider>,
  );
  await userEvent.click(screen.getByRole("button", { name: "Select best model" }));

  expect(await screen.findByText("Quality 0.90 (benchmark) · latency measured")).toBeInTheDocument();
  expect(screen.getByText("Quality not measured · latency estimated from tags")).toBeInTheDocument();
});
