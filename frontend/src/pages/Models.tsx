import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Boxes, Cpu, RefreshCw, SearchX, Wrench } from "lucide-react";
import { apiList } from "../lib/api";
import { fmtNumber } from "../lib/format";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  PageHeader,
  PageSkeleton,
  SearchInput,
  StatCard,
  cn,
} from "../components/ui";

type Model = {
  id: string;
  name: string;
  provider: string;
  model_id: string;
  context_window: number;
  cost_input_per_1k: number;
  cost_output_per_1k: number;
  supports_tools: boolean;
  supports_vision: boolean;
  active: boolean;
  tags: string[];
};

const providerAvatar: Record<string, string> = {
  anthropic: "bg-amber-50 text-amber-700",
  openai: "bg-emerald-50 text-emerald-700",
  google: "bg-sky-50 text-sky-700",
  meta: "bg-indigo-50 text-indigo-700",
  mistral: "bg-orange-50 text-orange-700",
};

export default function Models() {
  const [query, setQuery] = useState("");
  const { data, isLoading, refetch, isFetching } = useQuery<Model[]>({
    queryKey: ["models"],
    queryFn: () => apiList("/models"),
  });

  if (isLoading) return <PageSkeleton />;

  const models = data ?? [];
  const filtered = models.filter((model) => {
    const needle = query.trim().toLowerCase();
    if (!needle) return true;
    return (
      model.name.toLowerCase().includes(needle) ||
      model.provider.toLowerCase().includes(needle) ||
      model.model_id.toLowerCase().includes(needle) ||
      model.tags.some((tag) => tag.toLowerCase().includes(needle))
    );
  });
  const providers = new Set(models.map((model) => model.provider));
  const active = models.filter((model) => model.active).length;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Efficiency"
        title="Model registry"
        description="Provider catalog with pricing, context limits and capability tags used by the routing policy."
        actions={
          <Button variant="secondary" onClick={() => refetch()}>
            <RefreshCw size={14} className={isFetching ? "animate-spin" : undefined} />
            Refresh
          </Button>
        }
      />

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 sm:gap-4">
        <StatCard index={0} label="Models" value={models.length} icon={Cpu} hint="Registered in this workspace" />
        <StatCard index={1} label="Active" value={active} icon={Boxes} tone="success" hint="Eligible for routing" />
        <StatCard index={2} label="Providers" value={providers.size} icon={Wrench} tone="neutral" hint="Distinct upstream vendors" />
      </div>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <SearchInput
          value={query}
          onChange={setQuery}
          placeholder="Search name, provider, model ID or tag…"
          className="sm:w-96"
        />
        <p className="text-xs text-ink-400">
          {filtered.length} of {models.length} models
        </p>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          icon={SearchX}
          title="No matching models"
          description="Try a different search term, or register models through the API."
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {filtered.map((model) => (
            <Card key={model.id} className="flex flex-col p-5 transition-shadow hover:shadow-lift">
              <div className="flex items-start gap-3">
                <span
                  className={cn(
                    "grid h-10 w-10 shrink-0 place-items-center rounded-xl text-xs font-bold uppercase",
                    providerAvatar[model.provider] ?? "bg-ink-100 text-ink-500",
                  )}
                >
                  {model.provider.slice(0, 2)}
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <h2 className="truncate text-sm font-semibold text-ink-900">{model.name}</h2>
                    {model.active ? (
                      <Badge tone="success" dot>
                        Active
                      </Badge>
                    ) : (
                      <Badge tone="neutral">Inactive</Badge>
                    )}
                  </div>
                  <p className="mt-0.5 truncate font-mono text-xs text-ink-400">{model.model_id}</p>
                </div>
              </div>

              <div className="mt-4 grid grid-cols-3 gap-2">
                <div className="rounded-lg bg-surface-subtle px-2.5 py-2">
                  <p className="text-xs uppercase tracking-wider text-ink-400">Context</p>
                  <p className="tabular mt-0.5 text-xs font-semibold text-ink-700">{fmtNumber(model.context_window)}</p>
                </div>
                <div className="rounded-lg bg-surface-subtle px-2.5 py-2">
                  <p className="text-xs uppercase tracking-wider text-ink-400">Input / 1k</p>
                  <p className="tabular mt-0.5 text-xs font-semibold text-ink-700">${model.cost_input_per_1k.toFixed(4)}</p>
                </div>
                <div className="rounded-lg bg-surface-subtle px-2.5 py-2">
                  <p className="text-xs uppercase tracking-wider text-ink-400">Output / 1k</p>
                  <p className="tabular mt-0.5 text-xs font-semibold text-ink-700">${model.cost_output_per_1k.toFixed(4)}</p>
                </div>
              </div>

              <div className="mt-auto flex flex-wrap items-center gap-1.5 pt-4">
                <span className="text-xs uppercase tracking-wider text-ink-400">{model.provider}</span>
                <span className="text-ink-200">·</span>
                {model.supports_tools && <Badge tone="info">tools</Badge>}
                {model.supports_vision && <Badge tone="accent">vision</Badge>}
                {model.tags
                  .filter((tag) => tag !== "tools" && tag !== "vision")
                  .map((tag) => (
                    <Badge key={tag} tone="neutral">
                      {tag}
                    </Badge>
                  ))}
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
