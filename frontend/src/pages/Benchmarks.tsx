import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../lib/api";

export default function Benchmarks() {
  const qc = useQueryClient();
  const { data: runs } = useQuery<any[]>({ queryKey: ["bench-runs"], queryFn: () => api("/benchmarks/runs") });
  const [results, setResults] = useState<any[] | null>(null);
  const [selectedRun, setSelectedRun] = useState<string | null>(null);

  const runMutation = useMutation({
    mutationFn: async () => {
      // seed dataset
      try {
        const ds = await api<any>("/evaluations/datasets", { method: "POST", body: JSON.stringify({ name: "bench-qa", description: "Benchmark QA", kind: "qa" }) });
        await api(`/evaluations/datasets/${ds.id}/items`, { method: "POST", body: JSON.stringify({ input: { prompt: "What is 2+2?" }, expected: { answer: "4" } }) });
        await api(`/evaluations/datasets/${ds.id}/items`, { method: "POST", body: JSON.stringify({ input: { prompt: "Capital of France?" }, expected: { answer: "Paris" } }) });
      } catch (e) {
        // likely exists
      }
      const models = await api<any[]>("/models");
      const model_ids = models.slice(0, 3).map((m) => m.id);
      const run = await api<any>("/benchmarks/runs", { method: "POST", body: JSON.stringify({ name: "Benchmark " + new Date().toLocaleString(), dataset: "bench-qa", config: { model_ids } }) });
      const executed = await api<any>(`/benchmarks/runs/${run.id}/execute`, { method: "POST" });
      const res = await api<any[]>(`/benchmarks/runs/${run.id}/results`);
      setResults(res);
      setSelectedRun(run.id);
      return executed;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["bench-runs"] }),
  });

  const loadResults = async (runId: string) => {
    setSelectedRun(runId);
    const res = await api<any[]>(`/benchmarks/runs/${runId}/results`);
    setResults(res);
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="text-2xl font-bold">Benchmarks</h2>
        <button onClick={() => runMutation.mutate()} disabled={runMutation.isPending} className="px-4 py-2 bg-brand-600 text-white rounded-lg text-sm hover:bg-brand-700 disabled:opacity-50">
          {runMutation.isPending ? "Running..." : "Run Benchmark"}
        </button>
      </div>
      {runMutation.isError && <div className="text-red-600 text-sm">{String(runMutation.error)}</div>}
      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-slate-600">
            <tr><th className="text-left p-3">Name</th><th className="text-left p-3">Dataset</th><th className="text-left p-3">Status</th><th className="text-left p-3">Actions</th></tr>
          </thead>
          <tbody>
            {(runs || []).map((r) => (
              <tr key={r.id} className="border-t border-slate-100">
                <td className="p-3">{r.name}</td>
                <td className="p-3">{r.dataset}</td>
                <td className="p-3">{r.status}</td>
                <td className="p-3"><button onClick={() => loadResults(r.id)} className="text-brand-600 text-sm">View</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {results && (
        <div className="bg-white rounded-xl border border-slate-200 p-4">
          <h3 className="font-semibold mb-3">Results {selectedRun && `(${selectedRun.slice(0, 8)})`}</h3>
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-slate-600">
              <tr><th className="text-left p-3">Model</th><th className="text-left p-3">Accuracy</th><th className="text-left p-3">P50 ms</th><th className="text-left p-3">P95 ms</th><th className="text-left p-3">Tokens</th><th className="text-left p-3">Cost</th></tr>
            </thead>
            <tbody>
              {results.map((r) => (
                <tr key={r.id} className="border-t border-slate-100">
                  <td className="p-3 font-mono text-xs">{r.model_id.slice(0, 8)}</td>
                  <td className="p-3">{(r.accuracy * 100).toFixed(1)}%</td>
                  <td className="p-3">{r.latency_ms_p50}</td>
                  <td className="p-3">{r.latency_ms_p95}</td>
                  <td className="p-3">{r.tokens_total}</td>
                  <td className="p-3">${r.cost_usd.toFixed(4)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
