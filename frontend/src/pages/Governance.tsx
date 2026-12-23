import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Gauge, Plus, RefreshCw, ShieldCheck, Target, Wallet } from "lucide-react";
import { BudgetForm, SloForm } from "../components/CreateForms";
import { apiList } from "../lib/api";
import { fmtMoney, fmtMs, fmtPct } from "../lib/format";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  PageHeader,
  PageSkeleton,
  ProgressBar,
  StatCard,
  StatusBadge,
} from "../components/ui";

type SLOStatus = {
  slo_id: string;
  name: string;
  agent_name: string | null;
  objective: number;
  window_days: number;
  window_start: string;
  status: string;
  meets_objective: boolean;
  success_rate: number | null;
  error_rate: number | null;
  latency_p95_ms: number;
  burn_rate: number | null;
  breaches: string[];
  evidence: Record<string, unknown>;
};

type BudgetStatus = {
  budget_id: string;
  name: string;
  agent_name: string | null;
  period: string;
  period_start: string;
  limit_usd: number;
  spend_usd: number;
  remaining_usd: number;
  utilization: number;
  alert_threshold: number;
  hard_stop: boolean;
  status: string;
};

export default function Governance() {
  const [form, setForm] = useState<"slo" | "budget" | null>(null);
  const { data: slos, isLoading, refetch, isFetching } = useQuery<SLOStatus[]>({
    queryKey: ["slo-status"],
    queryFn: () => apiList("/slos/status"),
  });
  const { data: budgets } = useQuery<BudgetStatus[]>({
    queryKey: ["budget-status"],
    queryFn: () => apiList("/budgets/status"),
  });

  if (isLoading) return <PageSkeleton />;

  const sloList = slos ?? [];
  const budgetList = budgets ?? [];
  const meeting = sloList.filter((slo) => slo.meets_objective).length;
  const atRisk = sloList.length - meeting;
  const budgetOk = budgetList.filter((budget) => budget.utilization < budget.alert_threshold).length;
  const budgetAlert = budgetList.length - budgetOk;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Reliability"
        title="Governance"
        description="Service objectives and spend budgets evaluated from the same trace evidence used for incident analysis."
        actions={
          <>
            <Button variant="secondary" onClick={() => refetch()}>
              <RefreshCw size={14} className={isFetching ? "animate-spin" : undefined} />
              Refresh
            </Button>
            <Button variant="secondary" onClick={() => setForm("budget")}>
              <Plus size={14} /> New budget
            </Button>
            <Button variant="accent" onClick={() => setForm("slo")}>
              <Plus size={14} /> New objective
            </Button>
          </>
        }
      />

      <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
        <StatCard
          index={0}
          label="SLOs meeting"
          value={meeting}
          icon={ShieldCheck}
          tone="success"
          hint={`${sloList.length} ${sloList.length === 1 ? "objective" : "objectives"} tracked`}
        />
        <StatCard index={1} label="SLOs at risk" value={atRisk} icon={Target} tone={atRisk > 0 ? "danger" : "neutral"} hint="Objective or burn-rate breach" />
        <StatCard
          index={2}
          label="Budgets healthy"
          value={budgetOk}
          icon={Wallet}
          tone="success"
          hint={`${budgetList.length} ${budgetList.length === 1 ? "budget" : "budgets"} tracked`}
        />
        <StatCard index={3} label="Budget alerts" value={budgetAlert} icon={AlertTriangle} tone={budgetAlert > 0 ? "warning" : "neutral"} hint="Above alert threshold" />
      </div>

      <section className="space-y-3">
        <div className="flex items-end justify-between">
          <div>
            <h2 className="text-sm font-semibold text-ink-800">Service objectives</h2>
            <p className="mt-0.5 text-xs text-ink-400">Success and latency targets over each rolling window.</p>
          </div>
          <Badge tone="neutral">
            {sloList.length} {sloList.length === 1 ? "SLO" : "SLOs"}
          </Badge>
        </div>

        {sloList.length === 0 ? (
          <EmptyState
            icon={ShieldCheck}
            title="No service objectives"
            description="Create an objective to track success and latency per agent."
          />
        ) : (
          <div className="grid gap-4 xl:grid-cols-2">
            {sloList.map((slo) => {
              const burn = slo.burn_rate ?? 0;
              return (
                <Card key={slo.slo_id} className="p-5">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="truncate text-sm font-semibold text-ink-900">{slo.name}</h3>
                        <StatusBadge status={slo.status} />
                      </div>
                      <p className="mt-0.5 text-xs text-ink-400">
                        {slo.agent_name ?? "All agents"} · {slo.window_days}-day window · target {fmtPct(slo.objective, 1)}
                      </p>
                    </div>
                    <div className="shrink-0 text-right">
                      <p className="tabular text-lg font-semibold text-ink-900">{fmtPct(slo.success_rate)}</p>
                      <p className="text-xs uppercase tracking-wider text-ink-400">success</p>
                    </div>
                  </div>

                  <div className="mt-4 space-y-1.5">
                    <div className="flex items-center justify-between text-xs text-ink-400">
                      <span>Objective</span>
                      <span className="tabular">{fmtPct(slo.success_rate)} / {fmtPct(slo.objective)}</span>
                    </div>
                    <ProgressBar
                      value={((slo.success_rate ?? 0) / Math.max(slo.objective, 0.0001)) * 100}
                      tone={slo.meets_objective ? "success" : "danger"}
                    />
                  </div>

                  <div className="mt-3 grid grid-cols-3 gap-2">
                    <div className="rounded-lg bg-surface-subtle px-2.5 py-2">
                      <p className="text-xs uppercase tracking-wider text-ink-400">P95 latency</p>
                      <p className="tabular mt-0.5 text-xs font-semibold text-ink-700">{fmtMs(slo.latency_p95_ms)}</p>
                    </div>
                    <div className="rounded-lg bg-surface-subtle px-2.5 py-2">
                      <p className="text-xs uppercase tracking-wider text-ink-400">Error rate</p>
                      <p className="tabular mt-0.5 text-xs font-semibold text-ink-700">{fmtPct(slo.error_rate)}</p>
                    </div>
                    <div className="rounded-lg bg-surface-subtle px-2.5 py-2">
                      <p className="text-xs uppercase tracking-wider text-ink-400">Burn rate</p>
                      <p className="tabular mt-0.5 text-xs font-semibold text-ink-700">{burn.toFixed(2)}</p>
                    </div>
                  </div>

                  {slo.breaches.length > 0 && (
                    <div className="mt-3 rounded-lg border border-danger-100 bg-danger-50 px-3 py-2">
                      <p className="text-xs font-semibold uppercase tracking-wider text-danger-700">Breaches</p>
                      <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs text-danger-700">
                        {slo.breaches.map((breach) => (
                          <li key={breach}>{breach}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </Card>
              );
            })}
          </div>
        )}
      </section>

      <section className="space-y-3">
        <div className="flex items-end justify-between">
          <div>
            <h2 className="text-sm font-semibold text-ink-800">Budgets</h2>
            <p className="mt-0.5 text-xs text-ink-400">Spend against hard limits, with alert thresholds per period.</p>
          </div>
          <Badge tone="neutral">
            {budgetList.length} {budgetList.length === 1 ? "budget" : "budgets"}
          </Badge>
        </div>

        {budgetList.length === 0 ? (
          <EmptyState
            icon={Wallet}
            title="No budgets"
            description="Create a daily, weekly or monthly budget to track spend and optionally hard-stop routing when exhausted."
          />
        ) : (
          <div className="grid gap-4 xl:grid-cols-2">
            {budgetList.map((budget) => {
              const tone = budget.utilization >= 1 ? "danger" : budget.utilization >= budget.alert_threshold ? "warning" : "success";
              return (
                <Card key={budget.budget_id} className="p-5">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="truncate text-sm font-semibold text-ink-900">{budget.name}</h3>
                        <StatusBadge status={budget.status} />
                        {budget.hard_stop && <Badge tone="dark">hard stop</Badge>}
                      </div>
                      <p className="mt-0.5 text-xs capitalize text-ink-400">
                        {budget.agent_name ?? "All agents"} · {budget.period}
                      </p>
                    </div>
                    <div className="shrink-0 text-right">
                      <p className="tabular text-lg font-semibold text-ink-900">{fmtPct(budget.utilization, 1)}</p>
                      <p className="text-xs uppercase tracking-wider text-ink-400">utilization</p>
                    </div>
                  </div>

                  <div className="mt-4 space-y-1.5">
                    <div className="flex items-center justify-between text-xs text-ink-400">
                      <span>
                        {fmtMoney(budget.spend_usd, 2)} spent of {fmtMoney(budget.limit_usd, 2)}
                      </span>
                      <span className="tabular">{fmtMoney(budget.remaining_usd, 2)} left</span>
                    </div>
                    <ProgressBar value={budget.utilization * 100} tone={tone} />
                    <div className="flex items-center justify-between text-xs text-ink-400">
                      <span>Alert at {fmtPct(budget.alert_threshold, 0)}</span>
                      <span className="flex items-center gap-1">
                        <Gauge size={10} /> {fmtPct(budget.utilization, 1)} used
                      </span>
                    </div>
                  </div>
                </Card>
              );
            })}
          </div>
        )}
      </section>

      {form === "slo" && <SloForm onClose={() => setForm(null)} />}
      {form === "budget" && <BudgetForm onClose={() => setForm(null)} />}
    </div>
  );
}
