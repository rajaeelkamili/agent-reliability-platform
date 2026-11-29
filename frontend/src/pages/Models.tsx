import { useQuery } from "@tanstack/react-query";
import { api } from "../lib/api";

type Model = {
  id: string;
  name: string;
  provider: string;
  model_id: string;
  context_window: number;
  cost_input_per_1k: number;
  cost_output_per_1k: number;
  active: boolean;
  tags: string[];
};

export default function Models() {
  const { data } = useQuery<Model[]>({ queryKey: ["models"], queryFn: () => api("/models") });
  return (
    <div className="space-y-4">
      <h2 className="text-2xl font-bold">Model Registry</h2>
      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-slate-600">
            <tr>
              <th className="text-left p-3">Name</th>
              <th className="text-left p-3">Provider</th>
              <th className="text-left p-3">Model ID</th>
              <th className="text-left p-3">Ctx</th>
              <th className="text-left p-3">Input $/1k</th>
              <th className="text-left p-3">Output $/1k</th>
              <th className="text-left p-3">Tags</th>
            </tr>
          </thead>
          <tbody>
            {(data || []).map((m) => (
              <tr key={m.id} className="border-t border-slate-100">
                <td className="p-3 font-medium">{m.name}</td>
                <td className="p-3">{m.provider}</td>
                <td className="p-3 font-mono text-xs">{m.model_id}</td>
                <td className="p-3">{m.context_window}</td>
                <td className="p-3">{m.cost_input_per_1k}</td>
                <td className="p-3">{m.cost_output_per_1k}</td>
                <td className="p-3">{m.tags.join(", ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
