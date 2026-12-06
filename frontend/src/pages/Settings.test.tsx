import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import Settings from "./Settings";
import { api, apiList } from "../lib/api";

vi.mock("../lib/api", () => ({
  api: vi.fn(),
  apiList: vi.fn(),
  getStoredApiKey: vi.fn(() => "aeth_current_prefix"),
  setStoredApiKey: vi.fn(),
  clearStoredApiKey: vi.fn(),
}));

const principal = {
  tenant_id: "t1",
  tenant_name: "Acme Labs",
  tenant_slug: "acme",
  project_id: "p1",
  project_name: "Production",
  project_slug: "production",
  api_key_id: "k1",
  scopes: ["admin"],
  is_bootstrap: false,
  auth_required: true,
};

const existingKey = {
  id: "k1",
  name: "ci-runner",
  key_prefix: "aeth_existing",
  project_id: "p1",
  scopes: ["read"],
  created_at: "2026-01-01T00:00:00Z",
  last_used_at: null,
  expires_at: null,
  revoked_at: null,
  status: "active",
};

function renderSettings() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <Settings />
    </QueryClientProvider>,
  );
}

describe("Settings", () => {
  beforeEach(() => {
    vi.mocked(apiList).mockResolvedValue([existingKey]);
    vi.mocked(api).mockImplementation((async (path: string) => {
      if (path === "/auth/me") return principal;
      throw new Error(`unexpected request to ${path}`);
    }) as typeof api);
  });

  it("shows the current tenant, session scopes and issued keys", async () => {
    renderSettings();

    expect(await screen.findByText("Acme Labs")).toBeInTheDocument();
    expect(screen.getByText("Production")).toBeInTheDocument();
    expect(await screen.findByText("ci-runner")).toBeInTheDocument();
    expect(screen.getByText("aeth_existing…")).toBeInTheDocument();
    expect(screen.getAllByText("admin").length).toBeGreaterThan(0);
    expect(apiList).toHaveBeenCalledWith("/auth/keys?limit=100");
  });

  it("creates a key with the selected scopes and shows the secret once", async () => {
    const created = {
      ...existingKey,
      id: "k2",
      name: "ci-evaluations",
      key_prefix: "aeth_new",
      key: "aeth_new_secret",
      scopes: ["read", "ingest"],
    };
    vi.mocked(api).mockImplementation((async (path: string) => {
      if (path === "/auth/me") return principal;
      if (path === "/auth/keys") return created;
      throw new Error(`unexpected request to ${path}`);
    }) as typeof api);

    const user = userEvent.setup();
    renderSettings();

    await screen.findByText("ci-runner");
    await user.type(screen.getByLabelText("Label"), "ci-evaluations");
    await user.click(screen.getByRole("button", { name: /ingest/i }));
    await user.click(screen.getByRole("button", { name: /create key/i }));

    await waitFor(() => {
      expect(api).toHaveBeenCalledWith(
        "/auth/keys",
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({
            name: "ci-evaluations",
            scopes: ["read", "ingest"],
            expires_in_days: 90,
          }),
        }),
      );
    });

    expect(await screen.findByText("Copy this key now")).toBeInTheDocument();
    expect(screen.getByText("aeth_new_secret")).toBeInTheDocument();
  });

  it("explains the read-only state for non-admin keys", async () => {
    vi.mocked(api).mockImplementation((async (path: string) => {
      if (path === "/auth/me") return { ...principal, scopes: ["read"] };
      throw new Error(`unexpected request to ${path}`);
    }) as typeof api);

    renderSettings();

    expect(await screen.findByText("Read-only session")).toBeInTheDocument();
    expect(screen.queryByText("Create a key")).not.toBeInTheDocument();
    expect(apiList).not.toHaveBeenCalled();
  });
});
