import { Routes, Route, NavLink } from "react-router-dom";
import {
  LayoutDashboard, Activity, Cpu, BarChart3, FlaskConical, Route as RouteIcon, DollarSign, AlertTriangle, GitBranch,
} from "lucide-react";
import Dashboard from "./pages/Dashboard";
import Traces from "./pages/Traces";
import Models from "./pages/Models";
import Benchmarks from "./pages/Benchmarks";
import Evaluations from "./pages/Evaluations";
import Routing from "./pages/Routing";
import Costs from "./pages/Costs";
import Experiments from "./pages/Experiments";
import Failures from "./pages/Failures";

const nav = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard },
  { to: "/traces", label: "Traces", icon: Activity },
  { to: "/models", label: "Models", icon: Cpu },
  { to: "/benchmarks", label: "Benchmarks", icon: BarChart3 },
  { to: "/evaluations", label: "Evaluations", icon: FlaskConical },
  { to: "/routing", label: "Routing", icon: RouteIcon },
  { to: "/costs", label: "Costs", icon: DollarSign },
  { to: "/failures", label: "Failures", icon: AlertTriangle },
  { to: "/experiments", label: "Experiments", icon: GitBranch },
];

export default function App() {
  return (
    <div className="flex min-h-screen">
      <aside className="w-64 bg-white border-r border-slate-200 p-4 flex flex-col">
        <div className="mb-6">
          <h1 className="text-lg font-bold text-brand-600">AETHER</h1>
          <p className="text-xs text-slate-500">Agent reliability control plane</p>
        </div>
        <nav className="space-y-1">
          {nav.map((n) => (
            <NavLink
              key={n.to}
              to={n.to}
              end={n.to === "/"}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3 py-2 rounded-lg text-sm ${isActive ? "bg-brand-50 text-brand-700 font-medium" : "text-slate-600 hover:bg-slate-100"}`
              }
            >
              <n.icon size={18} /> {n.label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <main className="flex-1 p-6 overflow-auto">
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/traces" element={<Traces />} />
          <Route path="/models" element={<Models />} />
          <Route path="/benchmarks" element={<Benchmarks />} />
          <Route path="/evaluations" element={<Evaluations />} />
          <Route path="/routing" element={<Routing />} />
          <Route path="/costs" element={<Costs />} />
          <Route path="/failures" element={<Failures />} />
          <Route path="/experiments" element={<Experiments />} />
        </Routes>
      </main>
    </div>
  );
}
