import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowDownRight,
  Coins,
  Database,
  Gauge,
  Lightbulb,
  RefreshCw,
  Route as RouteIcon,
  Sparkles,
  Wallet,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { api, apiList } from "../lib/api";
import { fmtDate, fmtMoney } from "../lib/format";
import { useClientPagination } from "../lib/pagination";
import { Pagination } from "../components/Pagination";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  PageHeader,
  PageSkeleton,
  StatCard,
  StatusBadge,
} from "../components/ui";

type Recommendation = {
  id: string;
  title: string;
  description: string;
  category: string;
  estimated_savings_usd: number;
  status: string;
  evidence: Record<string, unknown>;
  created_at: string;
};

function categoryIcon(category: string): LucideIcon {
  switch (category) {
    case "routing":
      return RouteIcon;
    case "caching":
      return Database;
    case "latency":
      return Gauge;
    default:
      return Lightbulb;
  }
}

export default function Costs() {
  const qc = useQueryClient();
  const { data, isLoading, refetch, isFetching } = useQuery<Recommendation[]>({
    queryKey: ["cost-recs"],
    queryFn: () => apiList("/costs/recommendations"),
  });
  const generate = useMutation({
    mutationFn: () => api<Recommendation[]>("/costs/recommendations/generate", { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["cost-recs"] }),
  });

  const recommendations = data ?? [];
  const paged = useClientPagination(recommendations, 6, recommendations.length);

  if (isLoading) return <PageSkeleton />;

  const totalSavings = recommendations.reduce((sum, rec) => sum + rec.estimated_savings_usd, 0);
  const open = recommendations.filter((rec) => rec.status === "open" || rec.status === "proposed").length;
  const applied = recommendations.filter((rec) => rec.status === "applied").length;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Efficiency"
        title="Cost optimization"
        description="Estimates that apply catalog prices to observed token usage. They do not measure quality, so benchmark a cheaper model before switching."
        actions={
          <>
            <Button variant="secondary" onClick={() => refetch()}>
              <RefreshCw size={14} className={isFetching ? "animate-spin" : undefined} />
              Refresh
            </Button>
            <Button variant="accent" onClick={() => generate.mutate()} loading={generate.isPending}>
              {!generate.isPending && <Sparkles size={14} />}
              Generate
            </Button>
          </>
        }
      />

      {generate.isError && (
        <div className="rounded-xl border border-danger-100 bg-danger-50 px-4 py-3 text-xs text-danger-700">
          {String(generate.error)}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          index={0}
          label="Potential savings"
          value={fmtMoney(totalSavings, 2)}
          icon={ArrowDownRight}
          tone="success"
          hint="Sum of open recommendations"
        />
        <StatCard
          index={1}
          label="Recommendations"
          value={recommendations.length}
          icon={Lightbulb}
          hint="Generated from telemetry"
        />
        <StatCard index={2} label="Open" value={open} icon={Wallet} tone="warning" hint="Awaiting review" />
        <StatCard index={3} label="Applied" value={applied} icon={Coins} tone="neutral" hint="Adopted changes" />
      </div>

      {recommendations.length === 0 ? (
        <EmptyState
          icon={Coins}
          title="No cost recommendations yet"
          description="Generation compares observed spend with cheaper eligible models and reports a recommendation only when the evidence supports one. With the current demo traffic there is no material saving to surface."
          action={
            <Button variant="accent" size="sm" onClick={() => generate.mutate()} loading={generate.isPending}>
              <Sparkles size={13} /> Generate recommendations
            </Button>
          }
          className="py-16"
        />
      ) : (
        <div className="grid gap-4 xl:grid-cols-2">
          {paged.items.map((rec) => {
            const Icon = categoryIcon(rec.category);
            return (
              <Card key={rec.id} className="p-5">
                <div className="flex items-start gap-3">
                  <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-success-50 text-success-600">
                    <Icon size={18} />
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-sm font-semibold text-ink-900">{rec.title}</h3>
                      <StatusBadge status={rec.status} />
                    </div>
                    <p className="mt-1 text-xs leading-relaxed text-ink-500">{rec.description}</p>
                  </div>
                  <div className="shrink-0 text-right">
                    <p className="tabular text-lg font-semibold text-success-600">{fmtMoney(rec.estimated_savings_usd, 2)}</p>
                    <p className="text-[10px] uppercase tracking-wider text-ink-300">est. savings</p>
                  </div>
                </div>
                <div className="mt-4 flex items-center justify-between border-t border-line pt-3">
                  <Badge tone="neutral">{rec.category}</Badge>
                  <span className="text-[10px] text-ink-300">{fmtDate(rec.created_at)}</span>
                </div>
              </Card>
            );
          })}
        </div>
      )}
      {recommendations.length > 0 && (
        <Pagination
          page={paged.page}
          pageSize={paged.pageSize}
          total={paged.total}
          onPage={paged.setPage}
          label="recommendations"
          className="rounded-xl border border-line bg-white"
        />
      )}
    </div>
  );
}
