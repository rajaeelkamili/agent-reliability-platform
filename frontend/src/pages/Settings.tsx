import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Archive,
  Database,
  KeyRound,
  Lock,
  LogOut,
  Plus,
  RefreshCw,
  RotateCw,
  ScrollText,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  AlertTriangle,
} from "lucide-react";
import { api, clearStoredApiKey, getStoredApiKey, setStoredApiKey } from "../lib/api";
import { fmtDate, fmtMoney, fmtMs, fmtNumber } from "../lib/format";
import { usePagedQuery } from "../lib/pagination";
import { Pagination } from "../components/Pagination";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  CopyButton,
  EmptyState,
  PageHeader,
  PageSkeleton,
  StatusBadge,
  Table,
  Td,
  Th,
  cn,
} from "../components/ui";

type Principal = {
  tenant_id: string;
  tenant_name: string;
  tenant_slug: string;
  project_id: string | null;
  project_name: string | null;
  project_slug: string | null;
  api_key_id: string | null;
  scopes: string[];
  is_bootstrap: boolean;
  auth_required: boolean;
};

type ApiKeyRead = {
  id: string;
  name: string;
  key_prefix: string;
  project_id: string | null;
  scopes: string[];
  created_at: string;
  last_used_at: string | null;
  expires_at: string | null;
  revoked_at: string | null;
  status: string;
};

type ApiKeyCreated = ApiKeyRead & { key: string };

const ALL_SCOPES = ["ingest", "read", "admin"] as const;

const scopeHelp: Record<string, string> = {
  ingest: "Write traces and telemetry",
  read: "Read dashboards and runs",
  admin: "Manage keys and configuration",
};

type RetentionPolicyResponse = {
  global_policy: Record<string, number | null>;
  override: Record<string, number | null>;
  effective: Record<string, number | null>;
  legal_hold: boolean;
  legal_hold_reason: string | null;
  legal_hold_set_at: string | null;
  legal_hold_set_by: string | null;
  updated_at: string | null;
};

type ArchiveSummary = {
  id: string | null;
  path: string;
  trace_count: number;
  span_count: number;
  size_bytes: number;
  sha256: string | null;
  window_started_at: string | null;
  window_ended_at: string | null;
};

type RetentionRunResponse = {
  dry_run: boolean;
  policy: Record<string, number | null>;
  purged: Record<string, number>;
  legal_hold: boolean;
  legal_hold_reason: string | null;
  archive: ArchiveSummary | null;
};

type ArchiveRead = {
  id: string;
  path: string;
  format: string;
  cutoff_at: string;
  window_started_at: string | null;
  window_ended_at: string | null;
  trace_count: number;
  span_count: number;
  size_bytes: number;
  sha256: string;
  created_at: string;
};

type ArchiveVerifyResponse = {
  id: string;
  ok: boolean;
  problems: string[];
  sha256_expected: string;
  sha256_actual: string;
};

type ArchivedSpan = {
  id: string;
  trace_id: string;
  parent_span_id: string | null;
  name: string;
  kind: string;
  status: string;
  started_at: string;
  ended_at: string | null;
  latency_ms: number | null;
  model: string | null;
  tokens_input: number;
  tokens_output: number;
  cost_usd: number;
  error: string | null;
};

type ArchivedTraceResponse = {
  archive: ArchiveRead;
  trace: {
    id: string;
    otel_trace_id: string | null;
    agent_name: string;
    status: string;
    started_at: string;
    ended_at: string | null;
    is_complete: boolean;
    total_tokens: number;
    total_cost_usd: number;
    metadata: Record<string, unknown>;
  };
  spans: ArchivedSpan[];
};

const TRACE_ID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function fmtBytes(value: number): string {
  if (value < 1024) return `${value} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let size = value / 1024;
  let unit = 0;
  while (size >= 1024 && unit < units.length - 1) {
    size /= 1024;
    unit += 1;
  }
  return `${size.toFixed(size >= 10 ? 0 : 1)} ${units[unit]}`;
}

type AuditEvent = {
  id: string;
  actor: string;
  actor_key_id: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
};

const RETENTION_FIELDS: Array<{ key: string; label: string; hint: string }> = [
  { key: "trace_days", label: "Traces", hint: "Traces and cascading spans" },
  { key: "failure_days", label: "Failures", hint: "Detected failure records" },
  { key: "eval_run_days", label: "Evaluation runs", hint: "Run results and scores" },
  { key: "benchmark_run_days", label: "Benchmark runs", hint: "Benchmark results" },
  { key: "routing_decision_days", label: "Routing decisions", hint: "Router audit trail" },
  { key: "ingest_batch_days", label: "Ingest batches", hint: "Idempotency records" },
  {
    key: "cost_recommendation_days",
    label: "Cost recommendations",
    hint: "Resolved recommendations",
  },
];

function retentionValue(value: number | null | undefined): string {
  if (value === null || value === undefined) return "keep forever";
  return value === 0 ? "keep forever" : `${value} days`;
}

function SecretPanel({ created, onDismiss }: { created: ApiKeyCreated; onDismiss: () => void }) {
  const current = getStoredApiKey();
  const isCurrent = Boolean(current && current.startsWith(created.key_prefix));
  return (
    <div className="rounded-2xl border border-accent-200 bg-accent-50/70 p-5">
      <div className="flex items-start gap-3">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-accent-600 text-white">
          <KeyRound size={17} />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-accent-900">Copy this key now</p>
          <p className="mt-0.5 text-xs text-accent-700">
            It is shown once and cannot be retrieved later. Store it in your secret manager.
          </p>
          <div className="mt-3 flex items-center gap-2 rounded-xl border border-accent-200 bg-white px-3 py-2">
            <code className="min-w-0 flex-1 truncate font-mono text-xs text-ink-700">{created.key}</code>
            <CopyButton value={created.key} />
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            {!isCurrent && (
              <Button
                size="sm"
                variant="accent"
                onClick={() => {
                  setStoredApiKey(created.key);
                  window.location.reload();
                }}
              >
                Use in this console
              </Button>
            )}
            {isCurrent && <Badge tone="success">Active in this browser</Badge>}
            <Button size="sm" variant="ghost" onClick={onDismiss}>
              Dismiss
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}

export default function Settings() {
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [scopes, setScopes] = useState<string[]>(["read"]);
  const [expiry, setExpiry] = useState("90");
  const [created, setCreated] = useState<ApiKeyCreated | null>(null);
  const [error, setError] = useState<string | null>(null);

  const { data: me, isLoading: meLoading } = useQuery<Principal>({
    queryKey: ["me"],
    queryFn: () => api("/auth/me"),
    retry: false,
  });

  const isAdmin = Boolean(me?.scopes.includes("admin"));

  const keys = usePagedQuery<ApiKeyRead>(["api-keys"], "/auth/keys", 10, {
    enabled: isAdmin,
  });

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["api-keys"] });
    void queryClient.invalidateQueries({ queryKey: ["me"] });
    void queryClient.invalidateQueries({ queryKey: ["audit"] });
  };

  const createKey = useMutation({
    mutationFn: () =>
      api<ApiKeyCreated>("/auth/keys", {
        method: "POST",
        body: JSON.stringify({
          name: name.trim(),
          scopes,
          expires_in_days: expiry === "never" ? null : Number(expiry),
        }),
      }),
    onSuccess: (data) => {
      setCreated(data);
      setName("");
      setError(null);
      invalidate();
    },
    onError: (err) => setError(err instanceof Error ? err.message : "Could not create the key."),
  });

  const revokeKey = useMutation({
    mutationFn: (id: string) => api<ApiKeyRead>(`/auth/keys/${id}`, { method: "DELETE" }),
    onSuccess: invalidate,
    onError: (err) => setError(err instanceof Error ? err.message : "Could not revoke the key."),
  });

  const rotateKey = useMutation({
    mutationFn: (id: string) =>
      api<ApiKeyCreated>(`/auth/keys/${id}/rotate`, { method: "POST" }),
    onSuccess: (data) => {
      setCreated(data);
      setError(null);
      invalidate();
    },
    onError: (err) => setError(err instanceof Error ? err.message : "Could not rotate the key."),
  });

  const canRead = Boolean(me?.scopes.some((scope) => scope === "read" || scope === "admin"));

  const retention = useQuery<RetentionPolicyResponse>({
    queryKey: ["retention"],
    queryFn: () => api("/admin/retention"),
    enabled: canRead,
    retry: false,
  });

  const audit = usePagedQuery<AuditEvent>(["audit"], "/audit", 10, {
    enabled: canRead,
    retry: false,
  });

  const archives = usePagedQuery<ArchiveRead>(["archives"], "/admin/archive", 5, {
    enabled: canRead,
    retry: false,
  });

  const [archiveNotice, setArchiveNotice] = useState<string | null>(null);
  const [archiveTraceId, setArchiveTraceId] = useState("");
  const [archiveTrace, setArchiveTrace] = useState<ArchivedTraceResponse | null>(null);
  const [archiveLookupError, setArchiveLookupError] = useState<string | null>(null);

  const verifyArchive = useMutation({
    mutationFn: (id: string) =>
      api<ArchiveVerifyResponse>(`/admin/archive/${id}/verify`, { method: "POST" }),
    onSuccess: (data) => {
      setArchiveNotice(
        data.ok
          ? "Archive verified: checksum and record counts match."
          : `Archive check failed: ${data.problems.join(", ")}.`,
      );
    },
    onError: (err) =>
      setArchiveNotice(err instanceof Error ? err.message : "Could not verify the archive."),
  });

  const lookupArchive = useMutation({
    mutationFn: (id: string) =>
      api<ArchivedTraceResponse>(`/admin/archive/traces/${id}`),
    onSuccess: (data) => {
      setArchiveTrace(data);
      setArchiveLookupError(null);
    },
    onError: (err) => {
      setArchiveTrace(null);
      setArchiveLookupError(
        err instanceof Error ? err.message : "Could not read the archive.",
      );
    },
  });

  const [retentionDraft, setRetentionDraft] = useState<Record<string, string>>({});
  const [retentionSyncedAt, setRetentionSyncedAt] = useState<string | null>(null);
  const [holdReason, setHoldReason] = useState("");
  const [retentionNotice, setRetentionNotice] = useState<string | null>(null);
  const [retentionError, setRetentionError] = useState<string | null>(null);

  useEffect(() => {
    if (!retention.data) return;
    // Only re-seed the form when the stored policy changes, so a background
    // refetch does not discard edits that are still in progress.
    const stamp = retention.data.updated_at ?? "none";
    if (retentionSyncedAt === stamp) return;
    setRetentionDraft(
      Object.fromEntries(
        RETENTION_FIELDS.map(({ key }) => {
          const value = retention.data?.override[key];
          return [key, value === null || value === undefined ? "" : String(value)];
        }),
      ),
    );
    setHoldReason(retention.data.legal_hold_reason ?? "");
    setRetentionSyncedAt(stamp);
  }, [retention.data, retentionSyncedAt]);

  const saveRetention = useMutation({
    mutationFn: () =>
      api<RetentionPolicyResponse>("/admin/retention", {
        method: "PATCH",
        body: JSON.stringify(
          Object.fromEntries(
            RETENTION_FIELDS.map(({ key }) => {
              const raw = (retentionDraft[key] ?? "").trim();
              return [key, raw === "" ? null : Number(raw)];
            }),
          ),
        ),
      }),
    onSuccess: (data) => {
      queryClient.setQueryData(["retention"], data);
      void queryClient.invalidateQueries({ queryKey: ["audit"] });
      setRetentionNotice("Retention policy saved.");
      setRetentionError(null);
    },
    onError: (err) =>
      setRetentionError(err instanceof Error ? err.message : "Could not save the policy."),
  });

  const setLegalHold = useMutation({
    mutationFn: (hold: boolean) =>
      api<RetentionPolicyResponse>("/admin/retention", {
        method: "PATCH",
        body: JSON.stringify({
          legal_hold: hold,
          legal_hold_reason: hold ? holdReason.trim() || null : null,
        }),
      }),
    onSuccess: (data) => {
      queryClient.setQueryData(["retention"], data);
      void queryClient.invalidateQueries({ queryKey: ["audit"] });
      setRetentionNotice(data.legal_hold ? "Legal hold applied." : "Legal hold released.");
      setRetentionError(null);
    },
    onError: (err) =>
      setRetentionError(err instanceof Error ? err.message : "Could not change the legal hold."),
  });

  const runRetention = useMutation({
    mutationFn: (dryRun: boolean) =>
      api<RetentionRunResponse>("/admin/retention/run", {
        method: "POST",
        body: JSON.stringify({ dry_run: dryRun }),
      }),
    onSuccess: (data) => {
      void queryClient.invalidateQueries({ queryKey: ["audit"] });
      if (data.legal_hold) {
        setRetentionNotice("Legal hold is active; nothing was deleted.");
        setRetentionError(null);
        return;
      }
      const total = Object.values(data.purged).reduce((sum, count) => sum + count, 0);
      const archived =
        data.archive && !data.dry_run
          ? ` Archived ${data.archive.trace_count} trace${
              data.archive.trace_count === 1 ? "" : "s"
            } (${data.archive.span_count} spans) before deletion.`
          : "";
      setRetentionNotice(
        data.dry_run
          ? `Preview: ${total} row${total === 1 ? "" : "s"} would be deleted.`
          : `Deleted ${total} row${total === 1 ? "" : "s"}.${archived}`,
      );
      setRetentionError(null);
    },
    onError: (err) =>
      setRetentionError(err instanceof Error ? err.message : "Could not run retention."),
  });

  if (meLoading) return <PageSkeleton />;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Workspace"
        title="API keys & access"
        description="Issue scoped credentials for ingestion, dashboards and automation. Keys are hashed server-side and shown once."
        actions={
          isAdmin ? (
            <Button
              variant="secondary"
              onClick={() => keys.refetch()}
              loading={keys.isFetching}
            >
              <RefreshCw size={14} />
              Refresh
            </Button>
          ) : undefined
        }
      />

      <div className="grid gap-4 md:grid-cols-3">
        <Card className="p-5">
          <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-ink-300">Tenant</p>
          <p className="mt-2 text-sm font-semibold text-ink-900">{me?.tenant_name ?? "—"}</p>
          <p className="mt-0.5 font-mono text-[11px] text-ink-400">{me?.tenant_slug}</p>
        </Card>
        <Card className="p-5">
          <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-ink-300">Project</p>
          <p className="mt-2 text-sm font-semibold text-ink-900">{me?.project_name ?? "All projects"}</p>
          <p className="mt-0.5 font-mono text-[11px] text-ink-400">{me?.project_slug ?? "—"}</p>
        </Card>
        <Card className="p-5">
          <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-ink-300">Session</p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {(me?.scopes ?? []).map((scope) => (
              <Badge key={scope} tone={scope === "admin" ? "accent" : "neutral"}>
                {scope}
              </Badge>
            ))}
          </div>
          <p className="mt-2 text-[11px] text-ink-400">
            {me?.is_bootstrap ? "Bootstrap key" : "Issued API key"} ·{" "}
            {me?.auth_required ? "auth enforced" : "auth optional in this environment"}
          </p>
        </Card>
      </div>

      {created && <SecretPanel created={created} onDismiss={() => setCreated(null)} />}

      {error && (
        <div className="rounded-xl border border-danger-100 bg-danger-50 px-4 py-3 text-xs text-danger-700">
          {error}
        </div>
      )}

      {!isAdmin ? (
        <EmptyState
          icon={Lock}
          title="Read-only session"
          description="Your API key does not include the admin scope, so keys cannot be listed or created here. Ask an administrator for an admin key."
        />
      ) : (
        <div className="grid gap-5 xl:grid-cols-12">
          <Card className="xl:col-span-4">
            <CardHeader
              title="Create a key"
              description="Choose the narrowest scope that works."
              action={<Badge tone="accent">admin</Badge>}
            />
            <form
              className="space-y-4 p-5"
              onSubmit={(event) => {
                event.preventDefault();
                if (!name.trim() || scopes.length === 0 || createKey.isPending) return;
                createKey.mutate();
              }}
            >
              <div>
                <label htmlFor="key-name" className="mb-1.5 block text-xs font-medium text-ink-600">
                  Label
                </label>
                <input
                  id="key-name"
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  placeholder="ci-evaluations"
                  maxLength={255}
                  className="field"
                />
              </div>

              <div>
                <p className="mb-1.5 text-xs font-medium text-ink-600">Scopes</p>
                <div className="space-y-2">
                  {ALL_SCOPES.map((scope) => {
                    const active = scopes.includes(scope);
                    return (
                      <button
                        key={scope}
                        type="button"
                        onClick={() =>
                          setScopes((current) =>
                            current.includes(scope)
                              ? current.filter((item) => item !== scope)
                              : [...current, scope],
                          )
                        }
                        className={cn(
                          "flex w-full items-center gap-3 rounded-xl border px-3 py-2.5 text-left transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-accent-300",
                          active
                            ? "border-accent-200 bg-accent-50/60"
                            : "border-line bg-white hover:bg-ink-50",
                        )}
                      >
                        <span
                          className={cn(
                            "grid h-4 w-4 shrink-0 place-items-center rounded border",
                            active ? "border-accent-600 bg-accent-600" : "border-ink-300 bg-white",
                          )}
                        >
                          {active && (
                            <svg viewBox="0 0 12 12" className="h-2.5 w-2.5" fill="none">
                              <path d="M2.5 6.2 5 8.5 9.5 3.5" stroke="white" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
                            </svg>
                          )}
                        </span>
                        <span className="min-w-0">
                          <span className="block font-mono text-xs font-semibold text-ink-800">{scope}</span>
                          <span className="block text-[10px] text-ink-400">{scopeHelp[scope]}</span>
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div>
                <label htmlFor="key-expiry" className="mb-1.5 block text-xs font-medium text-ink-600">
                  Expiry
                </label>
                <select
                  id="key-expiry"
                  value={expiry}
                  onChange={(event) => setExpiry(event.target.value)}
                  className="field"
                >
                  <option value="30">30 days</option>
                  <option value="90">90 days</option>
                  <option value="365">1 year</option>
                  <option value="never">Never</option>
                </select>
              </div>

              <Button
                type="submit"
                className="w-full"
                loading={createKey.isPending}
                disabled={!name.trim() || scopes.length === 0}
              >
                <Plus size={14} />
                Create key
              </Button>
              <p className="flex items-start gap-1.5 text-[10px] leading-relaxed text-ink-300">
                <ShieldCheck size={12} className="mt-0.5 shrink-0" />
                Admin keys can manage other keys. Prefer separate ingest and read keys per service.
              </p>
            </form>
          </Card>

          <Card className="xl:col-span-8">
            <CardHeader
              title="Issued keys"
              description="Only a hash and display prefix are stored. Revocation is immediate."
              action={<Badge tone="neutral">{keys.total}</Badge>}
            />
            <div className="mt-4">
              {keys.isLoading ? (
                <div className="space-y-2 px-5 pb-5">
                  {[0, 1, 2].map((i) => (
                    <div key={i} className="h-12 animate-pulse rounded-lg bg-ink-100/70" />
                  ))}
                </div>
              ) : (keys.data?.items.length ?? 0) === 0 ? (
                <div className="px-5 pb-5">
                  <EmptyState
                    icon={KeyRound}
                    title="No keys yet"
                    description="Create the first scoped key to connect an SDK, a CI job or another service."
                  />
                </div>
              ) : (
                <Table>
                  <thead>
                    <tr>
                      <Th>Key</Th>
                      <Th>Scopes</Th>
                      <Th>Status</Th>
                      <Th>Last used</Th>
                      <Th>Created</Th>
                      <Th className="text-right">Actions</Th>
                    </tr>
                  </thead>
                  <tbody>
                    {keys.data?.items.map((key) => {
                      const current = getStoredApiKey();
                      const isCurrent = Boolean(current && current.startsWith(key.key_prefix));
                      return (
                        <tr key={key.id} className="transition-colors hover:bg-ink-50/60">
                          <Td>
                            <div className="flex items-center gap-2">
                              <div className="min-w-0">
                                <p className="truncate text-xs font-semibold text-ink-800">{key.name}</p>
                                <p className="mt-0.5 flex items-center gap-1 font-mono text-[10px] text-ink-400">
                                  {key.key_prefix}…
                                  <CopyButton value={key.key_prefix} />
                                </p>
                              </div>
                              {isCurrent && <Badge tone="accent">this session</Badge>}
                            </div>
                          </Td>
                          <Td>
                            <div className="flex flex-wrap gap-1">
                              {key.scopes.map((scope) => (
                                <Badge key={scope} tone={scope === "admin" ? "accent" : "neutral"}>
                                  {scope}
                                </Badge>
                              ))}
                            </div>
                          </Td>
                          <Td>
                            <StatusBadge status={key.status} />
                          </Td>
                          <Td>
                            <span className="text-[11px] text-ink-400">
                              {key.last_used_at ? fmtDate(key.last_used_at) : "Never"}
                            </span>
                          </Td>
                          <Td>
                            <span className="text-[11px] text-ink-400">{fmtDate(key.created_at)}</span>
                          </Td>
                          <Td>
                            <div className="flex items-center justify-end gap-1">
                              <button
                                onClick={() => {
                                  if (
                                    window.confirm(
                                      `Rotate “${key.name}”? The current key stops working immediately.`,
                                    )
                                  ) {
                                    rotateKey.mutate(key.id);
                                  }
                                }}
                                disabled={key.status !== "active" || rotateKey.isPending}
                                title="Rotate key"
                                className="grid h-7 w-7 place-items-center rounded-lg text-ink-400 transition-colors hover:bg-ink-100 hover:text-ink-700 disabled:cursor-not-allowed disabled:opacity-40"
                              >
                                <RotateCw size={13} />
                              </button>
                              <button
                                onClick={() => {
                                  if (
                                    window.confirm(
                                      `Revoke “${key.name}”? This cannot be undone.`,
                                    )
                                  ) {
                                    revokeKey.mutate(key.id);
                                  }
                                }}
                                disabled={key.status === "revoked" || revokeKey.isPending}
                                title="Revoke key"
                                className="grid h-7 w-7 place-items-center rounded-lg text-ink-400 transition-colors hover:bg-danger-50 hover:text-danger-600 disabled:cursor-not-allowed disabled:opacity-40"
                              >
                                <Trash2 size={13} />
                              </button>
                            </div>
                          </Td>
                        </tr>
                      );
                    })}
                  </tbody>
                </Table>
              )}
              {!keys.isLoading && (keys.total > 0) && (
                <Pagination
                  page={keys.page}
                  pageSize={keys.pageSize}
                  total={keys.total}
                  onPage={keys.setPage}
                  label="keys"
                />
              )}
            </div>
          </Card>
        </div>
      )}

      {canRead && (
        <Card>
          <CardHeader
            title="Data retention"
            description="Operational history only. Registry and governance records are never purged; traces are archived first when cold storage is enabled."
            action={
              <Badge tone={retention.data?.legal_hold ? "danger" : "neutral"}>
                {retention.data?.legal_hold ? "legal hold" : "no hold"}
              </Badge>
            }
          />
          <div className="space-y-5 p-5">
            {retention.isError ? (
              <p className="rounded-xl border border-danger-100 bg-danger-50 px-4 py-3 text-xs text-danger-700">
                Retention policy is unavailable. Read scope is required.
              </p>
            ) : retention.isLoading || !retention.data ? (
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                {RETENTION_FIELDS.map(({ key }) => (
                  <div key={key} className="h-16 animate-pulse rounded-lg bg-ink-100/70" />
                ))}
              </div>
            ) : (
              <>
                <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
                  {RETENTION_FIELDS.map(({ key, label, hint }) => {
                    const globalValue = retention.data?.global_policy[key];
                    const effectiveValue = retention.data?.effective[key];
                    return (
                      <div key={key}>
                        <label
                          htmlFor={`retention-${key}`}
                          className="mb-1.5 block text-xs font-medium text-ink-600"
                        >
                          {label}
                        </label>
                        {isAdmin ? (
                          <input
                            id={`retention-${key}`}
                            type="number"
                            min={0}
                            className="field"
                            placeholder={`inherit (${retentionValue(globalValue)})`}
                            value={retentionDraft[key] ?? ""}
                            onChange={(event) =>
                              setRetentionDraft((current) => ({
                                ...current,
                                [key]: event.target.value,
                              }))
                            }
                          />
                        ) : (
                          <p className="text-sm font-semibold text-ink-800">
                            {retentionValue(effectiveValue)}
                          </p>
                        )}
                        <p className="mt-1 text-[10px] text-ink-400">
                          {hint} · global {retentionValue(globalValue)}
                          {isAdmin && ` · effective ${retentionValue(effectiveValue)}`}
                        </p>
                      </div>
                    );
                  })}
                </div>

                <div
                  className={cn(
                    "rounded-xl border p-4",
                    retention.data.legal_hold
                      ? "border-danger-100 bg-danger-50/60"
                      : "border-line bg-ink-50/40",
                  )}
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="flex items-start gap-2.5">
                      <span
                        className={cn(
                          "grid h-8 w-8 shrink-0 place-items-center rounded-lg",
                          retention.data.legal_hold
                            ? "bg-danger-100 text-danger-600"
                            : "bg-ink-100 text-ink-500",
                        )}
                      >
                        <ShieldAlert size={15} />
                      </span>
                      <div>
                        <p className="text-xs font-semibold text-ink-800">Legal hold</p>
                        <p className="mt-0.5 text-[11px] text-ink-400">
                          Blocks all deletion for this tenant until released. Use for litigation,
                          audits or an active investigation.
                        </p>
                        {retention.data.legal_hold && (
                          <p className="mt-1.5 text-[11px] text-danger-700">
                            {retention.data.legal_hold_reason ?? "No reason recorded"} · set{" "}
                            {retention.data.legal_hold_set_at
                              ? fmtDate(retention.data.legal_hold_set_at)
                              : "—"}
                          </p>
                        )}
                      </div>
                    </div>
                    {isAdmin && (
                      <Button
                        size="sm"
                        variant={retention.data.legal_hold ? "secondary" : "danger"}
                        loading={setLegalHold.isPending}
                        onClick={() => {
                          if (
                            !retention.data?.legal_hold &&
                            !window.confirm(
                              "Apply a legal hold? Retention runs will delete nothing until it is released.",
                            )
                          ) {
                            return;
                          }
                          setLegalHold.mutate(!retention.data?.legal_hold);
                        }}
                      >
                        {retention.data.legal_hold ? "Release hold" : "Apply hold"}
                      </Button>
                    )}
                  </div>
                  {isAdmin && !retention.data.legal_hold && (
                    <input
                      value={holdReason}
                      onChange={(event) => setHoldReason(event.target.value)}
                      placeholder="Reason (optional): case reference, auditor, ..."
                      maxLength={255}
                      className="field mt-3"
                    />
                  )}
                </div>

                {(retentionNotice || retentionError) && (
                  <p
                    className={cn(
                      "rounded-xl px-4 py-2.5 text-xs",
                      retentionError
                        ? "border border-danger-100 bg-danger-50 text-danger-700"
                        : "border border-line bg-ink-50 text-ink-600",
                    )}
                  >
                    {retentionError ?? retentionNotice}
                  </p>
                )}

                {isAdmin && (
                  <div className="flex flex-wrap items-center justify-end gap-2">
                    <Button
                      variant="ghost"
                      loading={runRetention.isPending && runRetention.variables === true}
                      disabled={runRetention.isPending}
                      onClick={() => runRetention.mutate(true)}
                    >
                      <RefreshCw size={14} />
                      Preview
                    </Button>
                    <Button
                      variant="secondary"
                      loading={runRetention.isPending && runRetention.variables === false}
                      disabled={runRetention.isPending || retention.data.legal_hold}
                      onClick={() => {
                        if (
                          window.confirm(
                            "Delete all rows older than the effective windows? This cannot be undone.",
                          )
                        ) {
                          runRetention.mutate(false);
                        }
                      }}
                    >
                      <Database size={14} />
                      Run now
                    </Button>
                    <Button
                      loading={saveRetention.isPending}
                      onClick={() => saveRetention.mutate()}
                    >
                      Save policy
                    </Button>
                  </div>
                )}
              </>
            )}
          </div>
        </Card>
      )}

      {canRead && (
        <Card>
          <CardHeader
            title="Cold archive"
            description="Expired traces are written to compressed objects before retention deletes them. Retrieve one by trace id, or verify a copy against the checksum recorded at archive time."
            action={<Badge tone="neutral">{archives.total} archives</Badge>}
          />
          <div className="mt-2">
            <div className="mx-5 mb-4 rounded-xl border border-line bg-ink-50/50 p-4">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
                <div className="min-w-0 flex-1">
                  <label
                    htmlFor="archive-trace-id"
                    className="mb-1.5 block text-xs font-medium text-ink-600"
                  >
                    Retrieve a trace from cold storage
                  </label>
                  <input
                    id="archive-trace-id"
                    value={archiveTraceId}
                    onChange={(event) => {
                      setArchiveTraceId(event.target.value);
                      setArchiveLookupError(null);
                    }}
                    placeholder="Paste a full trace UUID"
                    spellCheck={false}
                    className="field font-mono"
                  />
                </div>
                <Button
                  variant="secondary"
                  disabled={!TRACE_ID_RE.test(archiveTraceId.trim()) || lookupArchive.isPending}
                  loading={lookupArchive.isPending}
                  onClick={() => lookupArchive.mutate(archiveTraceId.trim())}
                >
                  <Archive size={14} />
                  Look up
                </Button>
              </div>
              {archiveLookupError && (
                <p className="mt-2 text-xs text-danger-600">{archiveLookupError}</p>
              )}
              {archiveTrace && (
                <div className="mt-3 rounded-xl border border-accent-200 bg-white p-4">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold text-ink-800">
                        {archiveTrace.trace.agent_name}
                      </p>
                      <p className="mt-0.5 text-[11px] text-ink-500">
                        {archiveTrace.trace.status} · started{" "}
                        {fmtDate(archiveTrace.trace.started_at)} ·{" "}
                        {archiveTrace.spans.length} span
                        {archiveTrace.spans.length === 1 ? "" : "s"}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <Badge tone="accent">Cold storage</Badge>
                      <span className="text-[11px] text-ink-400">
                        {fmtBytes(archiveTrace.archive.size_bytes)}
                      </span>
                    </div>
                  </div>
                  <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
                    {[
                      ["Tokens", fmtNumber(archiveTrace.trace.total_tokens)],
                      ["Cost", fmtMoney(archiveTrace.trace.total_cost_usd)],
                      ["Spans", fmtNumber(archiveTrace.spans.length)],
                      ["Archived", fmtDate(archiveTrace.archive.created_at)],
                    ].map(([label, value]) => (
                      <div key={label} className="rounded-lg bg-ink-50 px-3 py-2">
                        <p className="text-[10px] uppercase tracking-wider text-ink-300">
                          {label}
                        </p>
                        <p className="mt-0.5 text-xs font-medium text-ink-700">{value}</p>
                      </div>
                    ))}
                  </div>
                  {archiveTrace.spans.length > 0 && (
                    <div className="mt-3 space-y-1">
                      {archiveTrace.spans.slice(0, 8).map((span) => (
                        <div
                          key={span.id}
                          className="flex items-center justify-between gap-3 border-b border-line/60 pb-1 text-[11px] last:border-0"
                        >
                          <span className="truncate text-ink-600">
                            <span className="font-mono text-[10px] text-ink-300">
                              {span.kind}
                            </span>{" "}
                            {span.name}
                          </span>
                          <span className="shrink-0 text-ink-400">
                            {span.model ? `${span.model} · ` : ""}
                            {fmtMs(span.latency_ms)}
                          </span>
                        </div>
                      ))}
                      {archiveTrace.spans.length > 8 && (
                        <p className="pt-1 text-[10px] text-ink-400">
                          +{archiveTrace.spans.length - 8} more spans in archive{" "}
                          {archiveTrace.archive.id.slice(0, 8)}
                        </p>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
            {archiveNotice && (
              <p className="mx-5 mb-3 rounded-xl border border-line bg-ink-50 px-4 py-2.5 text-xs text-ink-600">
                {archiveNotice}
              </p>
            )}
            {archives.isLoading ? (
              <div className="space-y-2 px-5 pb-5">
                {[0, 1, 2].map((i) => (
                  <div key={i} className="h-10 animate-pulse rounded-lg bg-ink-100/70" />
                ))}
              </div>
            ) : (archives.data?.items.length ?? 0) === 0 ? (
              <div className="px-5 pb-5">
                <EmptyState
                  icon={Archive}
                  title="No archives yet"
                  description="When retention expires a trace with archiving enabled, its manifest appears here."
                />
              </div>
            ) : (
              <Table>
                <thead>
                  <tr>
                    <Th>Archived</Th>
                    <Th>Window</Th>
                    <Th>Records</Th>
                    <Th>Size</Th>
                    <Th>SHA-256</Th>
                    {isAdmin && <Th className="text-right">Verify</Th>}
                  </tr>
                </thead>
                <tbody>
                  {(archives.data?.items ?? []).map((item) => (
                    <tr key={item.id} className="transition-colors hover:bg-ink-50/60">
                      <Td>
                        <span className="text-[11px] text-ink-400">{fmtDate(item.created_at)}</span>
                      </Td>
                      <Td>
                        <span className="text-[11px] text-ink-500">
                          {item.window_started_at ? fmtDate(item.window_started_at) : "—"} →{" "}
                          {item.window_ended_at ? fmtDate(item.window_ended_at) : "—"}
                        </span>
                      </Td>
                      <Td>
                        <span className="text-[11px] text-ink-500">
                          {item.trace_count} traces · {item.span_count} spans
                        </span>
                      </Td>
                      <Td>
                        <span className="text-[11px] text-ink-500">{fmtBytes(item.size_bytes)}</span>
                      </Td>
                      <Td>
                        <code className="font-mono text-[10px] text-ink-400">
                          {item.sha256.slice(0, 12)}…
                        </code>
                      </Td>
                      {isAdmin && (
                        <Td>
                          <div className="flex justify-end">
                            <Button
                              size="sm"
                              variant="ghost"
                              loading={verifyArchive.isPending && verifyArchive.variables === item.id}
                              disabled={verifyArchive.isPending}
                              onClick={() => verifyArchive.mutate(item.id)}
                            >
                              <Archive size={13} />
                              Verify
                            </Button>
                          </div>
                        </Td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </Table>
            )}
            {!archives.isLoading && archives.total > 5 && (
              <Pagination
                page={archives.page}
                pageSize={archives.pageSize}
                total={archives.total}
                onPage={archives.setPage}
                label="archives"
              />
            )}
          </div>
        </Card>
      )}

      {canRead && (
        <Card>
          <CardHeader
            title="Audit trail"
            description="Append-only history of key and retention changes. Newest first."
            action={<Badge tone="neutral">{audit.total} events</Badge>}
          />
          <div className="mt-2">
            {audit.isError ? (
              <p className="px-5 pb-5 text-xs text-ink-400">
                Audit history is unavailable. Read scope is required.
              </p>
            ) : audit.isLoading ? (
              <div className="space-y-2 px-5 pb-5">
                {[0, 1, 2].map((i) => (
                  <div key={i} className="h-10 animate-pulse rounded-lg bg-ink-100/70" />
                ))}
              </div>
            ) : (audit.data?.items.length ?? 0) === 0 ? (
              <div className="px-5 pb-5">
                <EmptyState
                  icon={ScrollText}
                  title="No audit events yet"
                  description="Creating or revoking a key, or changing retention, will appear here."
                />
              </div>
            ) : (
              <Table>
                <thead>
                  <tr>
                    <Th>When</Th>
                    <Th>Action</Th>
                    <Th>Actor</Th>
                    <Th>Resource</Th>
                  </tr>
                </thead>
                <tbody>
                  {audit.data?.items.map((event) => (
                    <tr key={event.id} className="transition-colors hover:bg-ink-50/60">
                      <Td>
                        <span className="text-[11px] text-ink-400">{fmtDate(event.created_at)}</span>
                      </Td>
                      <Td>
                        <span className="font-mono text-[11px] font-semibold text-ink-700">
                          {event.action}
                        </span>
                      </Td>
                      <Td>
                        <span className="font-mono text-[11px] text-ink-500">{event.actor}</span>
                      </Td>
                      <Td>
                        <span className="text-[11px] text-ink-500">
                          {event.resource_type}
                          {event.resource_id && (
                            <span className="ml-1 font-mono text-[10px] text-ink-300">
                              {event.resource_id.slice(0, 8)}
                            </span>
                          )}
                        </span>
                      </Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            )}
            {!audit.isLoading && (audit.total > 0) && (
              <Pagination
                page={audit.page}
                pageSize={audit.pageSize}
                total={audit.total}
                onPage={audit.setPage}
                label="events"
              />
            )}
          </div>
        </Card>
      )}

      <Card className="flex flex-col gap-3 p-5 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-3">
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-ink-100/70 text-ink-500">
            <AlertTriangle size={16} />
          </span>
          <div>
            <p className="text-sm font-semibold text-ink-800">End this browser session</p>
            <p className="mt-0.5 text-xs text-ink-400">
              Clears the key from local storage. Server-side keys are unaffected.
            </p>
          </div>
        </div>
        <Button
          variant="secondary"
          onClick={() => {
            clearStoredApiKey();
            window.location.reload();
          }}
          disabled={!getStoredApiKey()}
        >
          <LogOut size={14} />
          Sign out
        </Button>
      </Card>
    </div>
  );
}
