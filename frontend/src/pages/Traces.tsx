import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../lib/api";

type Trace = {
  id: string;
  agent_name: string;
  status: string;
  started_at: string;
  total_tokens: number;
  total_cost_usd: number;
};

export default function Traces() {
  const qc = useQueryClient();
  const { data } = useQuery<{ items: Trace[]; total: number }>({ queryKey: ["traces"], queryFn: () => api("/traces?limit=100") });
  const [selected, setSelected] = useState<string | null>(null);
  const { data: detail } = useQuery<any>({ queryKey: ["trace", selected], queryFn: () => api(`/traces/${selected}`), enabled: !!selected });

  const seed = useMutation({
    mutationFn: async () => {
      const trace = await api<Trace>("/traces", {
        method: "POST",
        body: JSON.stringify({ agent_name: "demo-agent", status: "running", metadata: { source: "ui" } }),
      });
      // add spans
      await api("/traces/spans", { method: "POST", body: JSON.stringify({ trace_id: trace.id, name: "llm_call", kind: "llm", status: "ok", tokens_input: 120, tokens_output: 80, cost_usd: 0.0003, model: "gpt-4o-mini", latency_ms: 420, input: { prompt: "hello" }, output: { text: "hi" } }) });
      await api("/traces/spans", { method: "POST", body: JSON.stringify({ trace_id: trace.id, name: "tool_search", kind: "tool", status: "ok", latency_ms: 90, input: { q: "x" }, output: { results: 3 } }) });
      await api(`/traces/${trace.id}/finalize`, { method: "POST" });
      await api(`/traces/${trace.id}/detect-failures`, { method: "POST" });
      return trace;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["traces"] }),
  });

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="text-2xl font-bold">Traces</h2>
        <button onClick={() => seed.mutate()} className="px-4 py-2 bg-brand-600 text-white rounded-lg text-sm hover:bg-brand-700">
          {seed.isPending ? "Creating..." : "Create Demo Trace"}
        </button>
      </div>
      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-slate-600">
            <tr>
              <th className="text-left p-3">Agent</th>
              <th className="text-left p-3">Status</th>
              <th className="text-left p-3">Started</th>
              <th className="text-left p-3">Tokens</th>
              <th className="text-left p-3">Cost</th>
            </tr>
          </thead>
          <tbody>
            {(data?.items || []).map((t) => (
              <tr key={t.id} className="border-t border-slate-100 hover:bg-slate-50 cursor-pointer" onClick={() => setSelected(t.id)}>
                <td className="p-3 font-medium">{t.agent_name}</td>
                <td className="p-3">{t.status}</td>
                <td className="p-3">{new Date(t.started_at).toLocaleString()}</td>
                <td className="p-3">{t.total_tokens}</td>
                <td className="p-3">${t.total_cost_usd.toFixed(4)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {selected && detail && (
        <div className="bg-white rounded-xl border border-slate-200 p-4">
          <div className="flex items-center justify-between mb-3">
            <h3 className="font-semibold">Trace Detail</h3>
            <button onClick={() => setSelected(null)} className="text-sm text-slate-500">Close</button>
          </div>
          <pre className="text-xs bg-slate-50 p-3 rounded overflow-auto max-h-96">{JSON.stringify(detail, null, 2)}</pre>
        </div>
      )}
    </div>
  );
}
