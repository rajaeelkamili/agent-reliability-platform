import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";

export default function Failures() {
  const qc = useQueryClient();
  const { data: failures } = useQuery<any[]>({ queryKey: ["failures"], queryFn: () => api("/failures?limit=200") });
  const detect = useMutation({
    mutationFn: () => api<any>("/failures/detect-all", { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["failures"] }),
  });

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="text-2xl font-bold">Failure Detection</h2>
        <button onClick={() => detect.mutate()} disabled={detect.isPending} className="px-4 py-2 bg-brand-600 text-white rounded-lg text-sm hover:bg-brand-700 disabled:opacity-50">
          {detect.isPending ? "Detecting..." : "Detect All"}
        </button>
      </div>
      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-slate-600">
            <tr><th className="text-left p-3">Type</th><th className="text-left p-3">Severity</th><th className="text-left p-3">Description</th><th className="text-left p-3">Detected</th></tr>
          </thead>
          <tbody>
            {(failures || []).map((f) => (
              <tr key={f.id} className="border-t border-slate-100">
                <td className="p-3 font-medium">{f.type}</td>
                <td className="p-3">{f.severity}</td>
                <td className="p-3">{f.description}</td>
                <td className="p-3 text-xs">{new Date(f.detected_at).toLocaleString()}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {(!failures || failures.length === 0) && <div className="text-slate-400 text-sm">No failures detected.</div>}
    </div>
  );
}
