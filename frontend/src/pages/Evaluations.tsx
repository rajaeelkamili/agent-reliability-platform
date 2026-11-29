import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../lib/api";

export default function Evaluations() {
  const qc = useQueryClient();
  const { data: datasets } = useQuery<any[]>({ queryKey: ["datasets"], queryFn: () => api("/evaluations/datasets") });
  const { data: runs } = useQuery<any[]>({ queryKey: ["eval-runs"], queryFn: () => api("/evaluations/runs") });
  const [metrics, setMetrics] = useState<any>(null);

  const runMutation = useMutation({
    mutationFn: async () => {
      let ds: any;
      try {
        ds = await api<any>("/evaluations/datasets", { method: "POST", body: JSON.stringify({ name: "eval-qa", description: "Eval QA", kind: "qa" }) });
      } catch (e) {
        ds = (datasets || []).find((d) => d.name === "eval-qa");
      }
      if (!ds) throw new Error("dataset not found");
      try {
        await api(`/evaluations/datasets/${ds.id}/items`, { method: "POST", body: JSON.stringify({ input: { prompt: "What is 2+2?" }, expected: { answer: "4" } }) });
      } catch {}
      const models = await api<any[]>("/models");
      const run = await api<any>("/evaluations/runs", { method: "POST", body: JSON.stringify({ dataset_id: ds.id, model_id: models[0]?.id }) });
      const executed = await api<any>(`/evaluations/runs/${run.id}/execute`, { method: "POST" });
      setMetrics(executed.metrics);
      return executed;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["datasets"] });
      qc.invalidateQueries({ queryKey: ["eval-runs"] });
    },
  });

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="text-2xl font-bold">Evaluations</h2>
        <button onClick={() => runMutation.mutate()} disabled={runMutation.isPending} className="px-4 py-2 bg-brand-600 text-white rounded-lg text-sm hover:bg-brand-700 disabled:opacity-50">
          {runMutation.isPending ? "Running..." : "Run Eval"}
        </button>
      </div>
      {runMutation.isError && <div className="text-red-600 text-sm">{String(runMutation.error)}</div>}
      {metrics && (
        <div className="bg-white rounded-xl border border-slate-200 p-4">
          <h3 className="font-semibold mb-2">Latest Metrics</h3>
          <pre className="text-xs bg-slate-50 p-3 rounded">{JSON.stringify(metrics, null, 2)}</pre>
        </div>
      )}
      <div className="bg-white rounded-xl border border-slate-200 p-4">
        <h3 className="font-semibold mb-2">Datasets ({datasets?.length || 0})</h3>
        <ul className="text-sm text-slate-600">{(datasets || []).map((d) => <li key={d.id}>{d.name} - {d.kind}</li>)}</ul>
      </div>
      <div className="bg-white rounded-xl border border-slate-200 p-4">
        <h3 className="font-semibold mb-2">Runs ({runs?.length || 0})</h3>
        <ul className="text-sm text-slate-600">{(runs || []).map((r) => <li key={r.id}>{r.id.slice(0, 8)} - {r.status}</li>)}</ul>
      </div>
    </div>
  );
}
