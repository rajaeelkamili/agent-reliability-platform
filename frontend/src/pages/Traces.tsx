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
  const { data: timeline } = useQuery<any>({ queryKey: ["timeline", selected], queryFn: () => api(`/traces/${selected}/timeline`), enabled: !!selected });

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
        <div className="bg-white rounded-xl border border-slate-200 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="font-semibold">Trace Detail</h3>
            <button onClick={() => setSelected(null)} className="text-sm text-slate-500">Close</button>
          </div>
          <div className="text-xs text-slate-600">
            wall clock: {timeline?.wall_clock_ms?.toFixed(1)} ms · critical path: {timeline?.critical_path_ms?.toFixed(1)} ms
            {timeline?.warnings?.length ? ` · warnings: ${timeline.warnings.join(", ")}` : ""}
          </div>
          {timeline && (
            <div className="space-y-1">
              {timeline.spans.map((s: any) => {
                const start = new Date(s.started_at).getTime();
                const traceStart = Math.min(...timeline.spans.map((x: any) => new Date(x.started_at).getTime()));
                const offset = Math.max(0, start - traceStart);
                const width = Math.max(2, s.latency_ms);
                const scale = timeline.wall_clock_ms > 0 ? 600 / timeline.wall_clock_ms : 1;
                return (
                  <div key={s.id} className="flex items-center gap-2 text-xs" style={{ paddingLeft: `${s.depth * 16}px` }}>
                    <div className="w-40 truncate" title={s.name}>{s.name}</div>
                    <div className="relative h-5 flex-1 bg-slate-100 rounded">
                      <div
                        className={`absolute top-0 h-5 rounded ${s.on_critical_path ? "bg-brand-600" : s.status === "error" ? "bg-red-500" : "bg-slate-400"}`}
                        style={{ left: `${offset * scale}px`, width: `${width * scale}px` }}
                        title={`${s.latency_ms} ms (self ${s.self_ms} ms)`}
                      />
                    </div>
                    <div className="w-24 text-right text-slate-500">{s.latency_ms.toFixed(1)} ms</div>
                  </div>
                );
              })}
            </div>
          )}
          <details className="text-xs">
            <summary className="cursor-pointer text-slate-500">Raw JSON</summary>
            <pre className="text-xs bg-slate-50 p-3 rounded overflow-auto max-h-96 mt-2">{JSON.stringify(detail, null, 2)}</pre>
          </details>
        </div>
      )}
    </div>
  );
}
