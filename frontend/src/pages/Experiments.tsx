import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../lib/api";

type Experiment = {
  id: string;
  name: string;
  status: string;
  baseline_model_id: string | null;
  candidate_model_id: string | null;
  dataset_id: string;
  traffic_percent: number;
  outcome: string | null;
  evidence: any;
};

export default function Experiments() {
  const qc = useQueryClient();
  const { data } = useQuery<{ items: Experiment[] }>({ queryKey: ["experiments"], queryFn: () => api("/experiments?limit=100") });
  const [selected, setSelected] = useState<string | null>(null);
  const { data: events } = useQuery<any>({ queryKey: ["exp-events", selected], queryFn: () => api(`/experiments/${selected}/events`), enabled: !!selected });

  const act = useMutation({
    mutationFn: async ({ id, action, body }: { id: string; action: string; body?: any }) => {
      return api(`/experiments/${id}/${action}`, { method: "POST", body: body ? JSON.stringify(body) : undefined });
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["experiments"] }),
  });

  const items = data?.items || [];

  return (
    <div className="space-y-4">
      <h2 className="text-2xl font-bold">Experiments</h2>
      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-slate-600">
            <tr>
              <th className="text-left p-3">Name</th>
              <th className="text-left p-3">Status</th>
              <th className="text-left p-3">Traffic %</th>
              <th className="text-left p-3">Outcome</th>
              <th className="text-left p-3">Actions</th>
            </tr>
          </thead>
          <tbody>
            {items.map((e) => (
              <tr key={e.id} className="border-t border-slate-100">
                <td className="p-3 font-medium">{e.name}</td>
                <td className="p-3">{e.status}</td>
                <td className="p-3">{e.traffic_percent}</td>
                <td className="p-3">{e.outcome || "-"}</td>
                <td className="p-3 space-x-2">
                  {e.status === "draft" && <button className="text-xs text-brand-600" onClick={() => act.mutate({ id: e.id, action: "submit" })}>submit</button>}
                  {e.status === "pending_approval" && <>
                    <button className="text-xs text-green-600" onClick={() => act.mutate({ id: e.id, action: "approve", body: { note: "ui" } })}>approve</button>
                    <button className="text-xs text-red-600" onClick={() => act.mutate({ id: e.id, action: "reject", body: { note: "ui" } })}>reject</button>
                  </>}
                  {e.status === "approved" && <button className="text-xs text-brand-600" onClick={() => act.mutate({ id: e.id, action: "start" })}>start</button>}
                  {e.status === "running" && <>
                    <button className="text-xs text-brand-600" onClick={() => act.mutate({ id: e.id, action: "evaluate" })}>evaluate</button>
                    <button className="text-xs text-amber-600" onClick={() => act.mutate({ id: e.id, action: "rollback", body: { reason: "ui" } })}>rollback</button>
                  </>}
                  <button className="text-xs text-slate-500" onClick={() => setSelected(e.id)}>events</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {selected && events && (
        <div className="bg-white rounded-xl border border-slate-200 p-4">
          <div className="flex items-center justify-between mb-2">
            <h3 className="font-semibold">Events</h3>
            <button onClick={() => setSelected(null)} className="text-sm text-slate-500">Close</button>
          </div>
          <ul className="text-xs space-y-1">
            {(events.items || events || []).map((ev: any, i: number) => (
              <li key={i} className="border-b border-slate-100 pb-1">
                <span className="font-medium">{ev.action}</span> · {new Date(ev.created_at).toLocaleString()}
                {ev.note ? ` — ${ev.note}` : ""}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
