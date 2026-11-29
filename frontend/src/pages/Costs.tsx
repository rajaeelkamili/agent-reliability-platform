import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";

export default function Costs() {
  const qc = useQueryClient();
  const { data: recs } = useQuery<any[]>({ queryKey: ["cost-recs"], queryFn: () => api("/costs/recommendations") });
  const gen = useMutation({
    mutationFn: () => api<any[]>("/costs/recommendations/generate", { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["cost-recs"] }),
  });

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="text-2xl font-bold">Cost Optimization</h2>
        <button onClick={() => gen.mutate()} disabled={gen.isPending} className="px-4 py-2 bg-brand-600 text-white rounded-lg text-sm hover:bg-brand-700 disabled:opacity-50">
          {gen.isPending ? "Generating..." : "Generate Recommendations"}
        </button>
      </div>
      <div className="space-y-3">
        {(recs || []).map((r) => (
          <div key={r.id} className="bg-white rounded-xl border border-slate-200 p-4">
            <div className="flex items-center justify-between">
              <h3 className="font-semibold">{r.title}</h3>
              <span className="text-sm text-emerald-600">${r.estimated_savings_usd.toFixed(2)} est. savings</span>
            </div>
            <p className="text-sm text-slate-600 mt-1">{r.description}</p>
            <span className="text-xs text-slate-400">{r.category} · {r.status}</span>
          </div>
        ))}
        {(!recs || recs.length === 0) && <div className="text-slate-400 text-sm">No recommendations yet.</div>}
      </div>
    </div>
  );
}
