import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import Settings from "./Settings";
import { api } from "../lib/api";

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

const retentionPolicy = {
  global_policy: {
    trace_days: 30,
    failure_days: 90,
    eval_run_days: 180,
    benchmark_run_days: 180,
    routing_decision_days: 90,
    ingest_batch_days: 7,
    cost_recommendation_days: 180,
  },
  override: {
    trace_days: null,
    failure_days: null,
    eval_run_days: null,
    benchmark_run_days: null,
    routing_decision_days: null,
    ingest_batch_days: null,
    cost_recommendation_days: null,
  },
  effective: {
    trace_days: 30,
    failure_days: 90,
    eval_run_days: 180,
    benchmark_run_days: 180,
    routing_decision_days: 90,
    ingest_batch_days: 7,
    cost_recommendation_days: 180,
  },
  legal_hold: false,
  legal_hold_reason: null,
  legal_hold_set_at: null,
  legal_hold_set_by: null,
  updated_at: "2026-01-01T00:00:00Z",
};

function page<T>(items: T[], total = items.length, limit = 10, offset = 0) {
  return { items, total, limit, offset };
}

function apiHandler(overrides: Record<string, unknown> = {}) {
  return (async (path: string) => {
    if (path === "/auth/me") return principal;
    if (path === "/admin/retention") return retentionPolicy;
    if (path.startsWith("/auth/keys?")) return page([existingKey], 1);
    if (path.startsWith("/audit?")) return page([]);
    if (path.startsWith("/admin/archive?")) return page([]);
    if (path in overrides) return overrides[path];
    throw new Error(`unexpected request to ${path}`);
  }) as typeof api;
}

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
    vi.mocked(api).mockImplementation(apiHandler());
  });

  it("shows the current tenant, session scopes and issued keys", async () => {
    renderSettings();

    expect(await screen.findByText("Acme Labs")).toBeInTheDocument();
    expect(screen.getByText("Production")).toBeInTheDocument();
    expect(await screen.findByText("ci-runner")).toBeInTheDocument();
    expect(screen.getByText("aeth_existing…")).toBeInTheDocument();
    expect(screen.getAllByText("admin").length).toBeGreaterThan(0);
    expect(api).toHaveBeenCalledWith("/auth/keys?limit=10&offset=0");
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
    vi.mocked(api).mockImplementation(apiHandler({ "/auth/keys": created }));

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

  it("renders recent audit events", async () => {
    vi.mocked(api).mockImplementation(
      (async (path: string) => {
        if (path === "/auth/me") return principal;
        if (path === "/admin/retention") return retentionPolicy;
        if (path.startsWith("/auth/keys?")) return page([existingKey], 1);
        if (path.startsWith("/audit?")) {
          return page([
            {
              id: "e1",
              actor: "api_key:k1",
              actor_key_id: "k1",
              action: "retention.run",
              resource_type: "retention_policy",
              resource_id: "r1",
              metadata: { dry_run: false },
              created_at: "2026-01-02T00:00:00Z",
            },
          ]);
        }
        throw new Error(`unexpected request to ${path}`);
      }) as typeof api,
    );

    renderSettings();

    expect(await screen.findByText("retention.run")).toBeInTheDocument();
    expect(screen.getByText("api_key:k1")).toBeInTheDocument();
    expect(screen.getByText("retention_policy")).toBeInTheDocument();
  });

  it("explains the read-only state for non-admin keys", async () => {
    vi.mocked(api).mockImplementation(
      (async (path: string) => {
        if (path === "/auth/me") return { ...principal, scopes: ["read"] };
        if (path === "/admin/retention") return retentionPolicy;
        throw new Error(`unexpected request to ${path}`);
      }) as typeof api,
    );

    renderSettings();

    expect(await screen.findByText("Read-only session")).toBeInTheDocument();
    expect(screen.queryByText("Create a key")).not.toBeInTheDocument();
    expect(api).not.toHaveBeenCalledWith(
      expect.stringContaining("/auth/keys?"),
    );
  });

  it("saves a retention override and keeps unmentioned windows inherited", async () => {
    vi.mocked(api).mockImplementation(apiHandler());

    const user = userEvent.setup();
    renderSettings();

    const traces = await screen.findByLabelText("Traces");
    await user.type(traces, "45");
    await user.click(screen.getByRole("button", { name: /save policy/i }));

    await waitFor(() => {
      expect(api).toHaveBeenCalledWith(
        "/admin/retention",
        expect.objectContaining({
          method: "PATCH",
          body: JSON.stringify({
            trace_days: 45,
            failure_days: null,
            eval_run_days: null,
            benchmark_run_days: null,
            routing_decision_days: null,
            ingest_batch_days: null,
            cost_recommendation_days: null,
          }),
        }),
      );
    });
    expect(await screen.findByText("Retention policy saved.")).toBeInTheDocument();
  });

  it("lists cold archives, retrieves a trace and verifies the recorded checksum", async () => {
    const archive = {
      id: "a1",
      path: "t1/dt=2026-01/a1.ndjson.gz",
      format: "ndjson.gz",
      cutoff_at: "2026-01-01T00:00:00Z",
      window_started_at: "2025-11-01T00:00:00Z",
      window_ended_at: "2025-11-02T00:00:00Z",
      trace_count: 3,
      span_count: 9,
      size_bytes: 2048,
      sha256: "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789",
      created_at: "2026-01-02T00:00:00Z",
    };
    const traceId = "11111111-1111-4111-8111-111111111111";
    const archivedTrace = {
      archive,
      trace: {
        id: traceId,
        otel_trace_id: null,
        agent_name: "archived-agent",
        status: "completed",
        started_at: "2025-11-01T12:00:00Z",
        ended_at: "2025-11-01T12:00:01Z",
        is_complete: true,
        total_tokens: 120,
        total_cost_usd: 0.0042,
        metadata: {},
      },
      spans: [
        {
          id: "s1",
          trace_id: traceId,
          parent_span_id: null,
          name: "plan",
          kind: "llm",
          status: "ok",
          started_at: "2025-11-01T12:00:00Z",
          ended_at: "2025-11-01T12:00:01Z",
          latency_ms: 40,
          model: "gpt-4o-mini",
          tokens_input: 10,
          tokens_output: 5,
          cost_usd: 0.0004,
          error: null,
        },
      ],
    };
    vi.mocked(api).mockImplementation(
      (async (path: string) => {
        if (path === "/auth/me") return principal;
        if (path === "/admin/retention") return retentionPolicy;
        if (path.startsWith("/auth/keys?")) return page([existingKey], 1);
        if (path.startsWith("/audit?")) return page([]);
        if (path.startsWith("/admin/archive?")) return page([archive], 1);
        if (path === `/admin/archive/traces/${traceId}`) return archivedTrace;
        if (path.endsWith("/verify")) {
          return {
            id: archive.id,
            ok: true,
            problems: [],
            sha256_expected: archive.sha256,
            sha256_actual: archive.sha256,
          };
        }
        throw new Error(`unexpected request to ${path}`);
      }) as typeof api,
    );

    const user = userEvent.setup();
    renderSettings();

    expect(await screen.findByText("Cold archive")).toBeInTheDocument();
    expect(await screen.findByText("3 traces · 9 spans")).toBeInTheDocument();
    expect(screen.getByText("2.0 KB")).toBeInTheDocument();

    const lookup = screen.getByRole("button", { name: /look up/i });
    const input = screen.getByLabelText("Retrieve a trace from cold storage");
    await user.type(input, "not-a-uuid");
    expect(lookup).toBeDisabled();

    await user.clear(input);
    await user.type(input, traceId);
    await user.click(lookup);

    expect(await screen.findByText("archived-agent")).toBeInTheDocument();
    expect(screen.getByText("Cold storage")).toBeInTheDocument();
    expect(screen.getByText(/1 span/)).toBeInTheDocument();
    expect(api).toHaveBeenCalledWith(`/admin/archive/traces/${traceId}`);

    await user.click(screen.getByRole("button", { name: /verify/i }));
    expect(
      await screen.findByText(/checksum and record counts match/i),
    ).toBeInTheDocument();
  });
});
