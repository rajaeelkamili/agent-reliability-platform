import { useQuery } from "@tanstack/react-query";
import { api } from "../lib/api";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from "recharts";

type Summary = {
  total_traces: number;
  success_rate: number;
  avg_latency_ms: number;
  total_cost_usd: number;
  total_tokens: number;
  failure_counts: Record<string, number>;
  model_usage: { model: string; calls: number; cost_usd: number }[];
  latency_histogram: { bucket: string; count: number }[];
};

export default function Dashboard() {
  const { data, isLoading } = useQuery<Summary>({ queryKey: ["summary"], queryFn: () => api("/analytics/summary") });

  if (isLoading) return <div>Loading...</div>;
  if (!data) return null;

  const cards = [
    { label: "Total Traces", value: data.total_traces },
    { label: "Success Rate", value: (data.success_rate * 100).toFixed(1) + "%" },
    { label: "Avg Latency", value: data.avg_latency_ms.toFixed(0) + " ms" },
    { label: "Total Cost", value: "$" + data.total_cost_usd.toFixed(4) },
    { label: "Total Tokens", value: data.total_tokens.toLocaleString() },
  ];

  return (
    <div className="space-y-6">
      <h2 className="text-2xl font-bold">Dashboard</h2>
      <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
        {cards.map((c) => (
          <div key={c.label} className="bg-white rounded-xl p-4 shadow-sm border border-slate-200">
            <div className="text-xs text-slate-500">{c.label}</div>
            <div className="text-xl font-semibold mt-1">{c.value}</div>
          </div>
        ))}
      </div>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div className="bg-white rounded-xl p-4 shadow-sm border border-slate-200">
          <h3 className="font-semibold mb-3">Model Usage</h3>
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={data.model_usage}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="model" tick={{ fontSize: 10 }} />
              <YAxis />
              <Tooltip />
              <Bar dataKey="calls" fill="#6366f1" />
            </BarChart>
          </ResponsiveContainer>
        </div>
        <div className="bg-white rounded-xl p-4 shadow-sm border border-slate-200">
          <h3 className="font-semibold mb-3">Latency Distribution</h3>
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={data.latency_histogram}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="bucket" tick={{ fontSize: 9 }} />
              <YAxis />
              <Tooltip />
              <Bar dataKey="count" fill="#10b981" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
      <div className="bg-white rounded-xl p-4 shadow-sm border border-slate-200">
        <h3 className="font-semibold mb-3">Failure Counts</h3>
        <div className="flex flex-wrap gap-3">
          {Object.entries(data.failure_counts).map(([k, v]) => (
            <span key={k} className="px-3 py-1 bg-red-50 text-red-700 rounded-full text-sm">{k}: {v}</span>
          ))}
          {Object.keys(data.failure_counts).length === 0 && <span className="text-slate-400 text-sm">No failures detected</span>}
        </div>
      </div>
    </div>
  );
}
