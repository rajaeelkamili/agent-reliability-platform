import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../lib/api";

export default function Routing() {
  const qc = useQueryClient();
  const { data: decisions } = useQuery<any[]>({ queryKey: ["routing-decisions"], queryFn: () => api("/routing/decisions") });
  const [task, setTask] = useState("Summarize a long document");
  const [maxCost, setMaxCost] = useState("");
  const [minQuality, setMinQuality] = useState("");

  const decide = useMutation({
    mutationFn: () =>
      api<any>("/routing/decide", {
        method: "POST",
        body: JSON.stringify({
          task,
          constraints: {
            ...(maxCost ? { max_cost_usd: parseFloat(maxCost) } : {}),
            ...(minQuality ? { min_quality: parseFloat(minQuality) } : {}),
          },
        }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["routing-decisions"] }),
  });

  return (
    <div className="space-y-4">
      <h2 className="text-2xl font-bold">Intelligent Model Routing</h2>
      <div className="bg-white rounded-xl border border-slate-200 p-4 space-y-3">
        <input value={task} onChange={(e) => setTask(e.target.value)} className="w-full border border-slate-300 rounded px-3 py-2 text-sm" placeholder="Task description" />
        <div className="flex gap-3">
          <input value={maxCost} onChange={(e) => setMaxCost(e.target.value)} className="border border-slate-300 rounded px-3 py-2 text-sm" placeholder="max cost usd" />
          <input value={minQuality} onChange={(e) => setMinQuality(e.target.value)} className="border border-slate-300 rounded px-3 py-2 text-sm" placeholder="min quality 0-1" />
          <button onClick={() => decide.mutate()} disabled={decide.isPending} className="px-4 py-2 bg-brand-600 text-white rounded-lg text-sm hover:bg-brand-700 disabled:opacity-50">
            {decide.isPending ? "Routing..." : "Route"}
          </button>
        </div>
        {decide.data && <pre className="text-xs bg-slate-50 p-3 rounded">{JSON.stringify(decide.data, null, 2)}</pre>}
      </div>
      <div className="bg-white rounded-xl border border-slate-200 p-4">
        <h3 className="font-semibold mb-2">History</h3>
        <ul className="text-sm text-slate-600 space-y-1">
          {(decisions || []).map((d) => (
            <li key={d.id} className="border-b border-slate-100 pb-1">{d.task} → {d.reason}</li>
          ))}
        </ul>
      </div>
    </div>
  );
}
