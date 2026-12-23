import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { api } from "../lib/api";
import { BudgetForm, SloForm } from "./CreateForms";

vi.mock("../lib/api", () => ({ api: vi.fn(async () => ({})), apiList: vi.fn(async () => []) }));

const show = (form: React.ReactNode) => render(<QueryClientProvider client={new QueryClient()}>{form}</QueryClientProvider>);
const sent = () => JSON.parse(String(vi.mocked(api).mock.lastCall?.[1]?.body));

it("creates an objective, converting percentages to ratios", async () => {
  const onClose = vi.fn();
  show(<SloForm onClose={onClose} />);
  await userEvent.type(screen.getByLabelText("Name"), "Support");
  const target = screen.getByLabelText("Target success rate (%)");
  await userEvent.clear(target);
  await userEvent.type(target, "99.9");
  await userEvent.click(screen.getByRole("button", { name: "Create objective" }));
  await waitFor(() => expect(onClose).toHaveBeenCalled());
  expect(sent()).toEqual({ name: "Support", agent_name: null, objective: 0.999, window_days: 7, latency_target_ms: null });
});

it("keeps the form open and shows why a budget was refused", async () => {
  vi.mocked(api).mockRejectedValueOnce(new Error("a budget with that name already exists"));
  const onClose = vi.fn();
  show(<BudgetForm onClose={onClose} />);
  await userEvent.type(screen.getByLabelText("Name"), "Monthly");
  await userEvent.type(screen.getByLabelText("Limit (USD)"), "20");
  await userEvent.click(screen.getByLabelText(/Block routing/));
  await userEvent.click(screen.getByRole("button", { name: "Create budget" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("already exists");
  expect(onClose).not.toHaveBeenCalled();
  expect(sent()).toMatchObject({ limit_usd: 20, alert_threshold: 0.8, hard_stop: true, period: "monthly" });
});
