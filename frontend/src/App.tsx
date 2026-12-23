import { lazy, Suspense, useEffect, useState } from "react";
import { NavLink, Route, Routes, useLocation } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  BookOpen,
  ChevronRight,
  Cpu,
  DollarSign,
  FlaskConical,
  GitBranch,
  KeyRound,
  LayoutDashboard,
  LogOut,
  Menu,
  Route as RouteIcon,
  Scale,
  ShieldCheck,
  X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { ApiError, api, clearStoredApiKey, getStoredApiKey } from "./lib/api";
import { PageSkeleton, cn } from "./components/ui";
import SignIn from "./components/SignIn";

const Dashboard = lazy(() => import("./pages/Dashboard"));
const Traces = lazy(() => import("./pages/Traces"));
const Models = lazy(() => import("./pages/Models"));
const Benchmarks = lazy(() => import("./pages/Benchmarks"));
const Compare = lazy(() => import("./pages/Compare"));
const Evaluations = lazy(() => import("./pages/Evaluations"));
const Routing = lazy(() => import("./pages/Routing"));
const Costs = lazy(() => import("./pages/Costs"));
const Experiments = lazy(() => import("./pages/Experiments"));
const Failures = lazy(() => import("./pages/Failures"));
const Governance = lazy(() => import("./pages/Governance"));
const Settings = lazy(() => import("./pages/Settings"));

type NavItem = { to: string; label: string; icon: LucideIcon };
type NavSection = { label: string; items: NavItem[] };

const sections: NavSection[] = [
  {
    label: "Overview",
    items: [{ to: "/", label: "Dashboard", icon: LayoutDashboard }],
  },
  {
    label: "Observability",
    items: [
      { to: "/traces", label: "Traces", icon: Activity },
      { to: "/failures", label: "Failures", icon: AlertTriangle },
    ],
  },
  {
    label: "Quality",
    items: [
      { to: "/compare", label: "Compare", icon: Scale },
      { to: "/evaluations", label: "Evaluations", icon: FlaskConical },
      { to: "/benchmarks", label: "Benchmarks", icon: BarChart3 },
      { to: "/experiments", label: "Experiments", icon: GitBranch },
    ],
  },
  {
    label: "Efficiency",
    items: [
      { to: "/routing", label: "Routing", icon: RouteIcon },
      { to: "/costs", label: "Costs", icon: DollarSign },
      { to: "/models", label: "Models", icon: Cpu },
    ],
  },
  {
    label: "Reliability",
    items: [{ to: "/governance", label: "Governance", icon: ShieldCheck }],
  },
  {
    label: "Workspace",
    items: [{ to: "/settings", label: "API keys", icon: KeyRound }],
  },
];

type CurrentPrincipal = {
  tenant_name: string;
  tenant_slug: string;
  project_name: string | null;
  project_slug: string | null;
  scopes: string[];
  is_bootstrap: boolean;
  auth_required: boolean;
};

const pageMeta: Record<string, { section: string; title: string }> = {
  "/": { section: "Overview", title: "Dashboard" },
  "/traces": { section: "Observability", title: "Traces" },
  "/failures": { section: "Observability", title: "Failures" },
  "/compare": { section: "Quality", title: "Compare" },
  "/evaluations": { section: "Quality", title: "Evaluations" },
  "/benchmarks": { section: "Quality", title: "Benchmarks" },
  "/experiments": { section: "Quality", title: "Experiments" },
  "/routing": { section: "Efficiency", title: "Routing" },
  "/costs": { section: "Efficiency", title: "Costs" },
  "/models": { section: "Efficiency", title: "Models" },
  "/governance": { section: "Reliability", title: "Governance" },
  "/settings": { section: "Workspace", title: "API keys" },
};

function BrandMark() {
  return (
    <div className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-accent-400 to-accent-600 shadow-glow">
      <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" aria-hidden>
        <path d="M12 3.5 20.5 20h-3.8L12 9.9 7.3 20H3.5L12 3.5Z" fill="white" />
        <path d="M8.7 14.7h6.6" stroke="white" strokeWidth="2" strokeLinecap="round" />
      </svg>
    </div>
  );
}

export default function App() {
  const location = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);
  const meta = pageMeta[location.pathname] ?? { section: "AETHER", title: "Console" };

  const { data: health } = useQuery<{ status: string; version: string }>({
    queryKey: ["health"],
    queryFn: () => api("/health/ready"),
    refetchInterval: 30_000,
    retry: false,
  });

  const {
    data: me,
    error: meError,
    isLoading: meLoading,
  } = useQuery<CurrentPrincipal>({
    queryKey: ["me"],
    queryFn: () => api("/auth/me"),
    retry: false,
    staleTime: 60_000,
  });

  useEffect(() => {
    setMobileOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    document.title = `${meta.title} · AETHER`;
  }, [meta.title]);

  const healthy = health?.status === "ok";
  const storedKey = getStoredApiKey();

  if (meLoading) {
    return (
      <div className="grid min-h-screen place-items-center bg-surface-subtle px-6">
        <div className="w-full max-w-md">
          <PageSkeleton />
        </div>
      </div>
    );
  }

  if (meError instanceof ApiError && meError.status === 401) {
    return <SignIn />;
  }

  const initials = (me?.tenant_name ?? "AE")
    .split(/\s+/)
    .map((part) => part[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  return (
    <div className="min-h-screen">
      {mobileOpen && (
        <button
          aria-label="Close navigation"
          onClick={() => setMobileOpen(false)}
          className="fixed inset-0 z-40 bg-ink-950/50 backdrop-blur-[2px] lg:hidden"
        />
      )}

      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-50 flex w-[252px] flex-col bg-ink-950 text-white transition-transform duration-300 lg:translate-x-0",
          mobileOpen ? "translate-x-0" : "-translate-x-full",
        )}
      >
        <div className="pointer-events-none absolute inset-0 grid-noise opacity-60" />
        <div className="pointer-events-none absolute inset-x-0 top-0 h-72 bg-[radial-gradient(120%_80%_at_0%_0%,rgba(108,92,247,0.28),transparent_65%)]" />

        <div className="relative flex h-16 items-center gap-3 px-5">
          <BrandMark />
          <div className="min-w-0">
            <p className="text-[15px] font-bold tracking-[0.16em] text-white">AETHER</p>
            <p className="truncate text-xs font-medium uppercase tracking-[0.14em] text-white/60">
              Agent reliability
            </p>
          </div>
          <button
            onClick={() => setMobileOpen(false)}
            className="ml-auto grid h-8 w-8 place-items-center rounded-lg text-white/60 hover:bg-white/10 hover:text-white lg:hidden"
            aria-label="Close navigation"
          >
            <X size={16} />
          </button>
        </div>

        <div className="relative px-3">
          <div className="flex items-center gap-3 rounded-xl bg-white/[0.04] px-3 py-2.5 ring-1 ring-inset ring-white/[0.07]">
            <div className="grid h-8 w-8 place-items-center rounded-lg bg-white/10 text-xs font-bold uppercase text-white/90">
              {me?.auth_required ? "KEY" : "DEV"}
            </div>
            <div className="min-w-0">
              <p className="truncate text-xs font-semibold text-white/90">
                {me?.tenant_name ?? "Local workspace"}
              </p>
              <p className="truncate text-xs text-white/60">
                {me?.project_name ?? me?.tenant_slug ?? "Development environment"}
              </p>
            </div>
            <span className={cn("ml-auto h-1.5 w-1.5 shrink-0 rounded-full", healthy ? "bg-success-500" : "bg-danger-500")} />
          </div>
        </div>

        <nav className="dark-scrollbar relative mt-4 flex-1 overflow-y-auto px-3 pb-4">
          {sections.map((section) => (
            <div key={section.label} className="mb-3">
              <p className="mb-1.5 px-3 text-xs font-semibold uppercase tracking-[0.12em] text-white/60">
                {section.label}
              </p>
              <div className="space-y-0.5">
                {section.items.map((item) => (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.to === "/"}
                    className={({ isActive }) =>
                      cn(
                        "group relative flex items-center gap-3 rounded-lg px-3 py-1.5 text-[13px] transition-colors",
                        isActive
                          ? "bg-white/[0.08] font-medium text-white"
                          : "text-white/60 hover:bg-white/[0.04] hover:text-white/80",
                      )
                    }
                  >
                    {({ isActive }) => (
                      <>
                        <span
                          className={cn(
                            "absolute left-0 h-4 w-0.5 rounded-full bg-accent-400 transition-opacity",
                            isActive ? "opacity-100" : "opacity-0",
                          )}
                        />
                        <item.icon
                          size={16}
                          strokeWidth={1.8}
                          className={isActive ? "text-accent-300" : "text-white/60 group-hover:text-white/60"}
                        />
                        <span className="truncate">{item.label}</span>
                      </>
                    )}
                  </NavLink>
                ))}
              </div>
            </div>
          ))}
        </nav>

        <div className="relative border-t border-white/[0.06] p-3">
          <div className="rounded-xl bg-white/[0.03] px-3 py-3 ring-1 ring-inset ring-white/[0.06]">
            <div className="flex items-center gap-2">
              <span
                className={cn(
                  "h-1.5 w-1.5 rounded-full",
                  healthy ? "animate-pulse-soft bg-success-500" : "bg-danger-500",
                )}
              />
              <p className="text-xs font-medium text-white/70">
                {healthy ? "All systems operational" : "API unreachable"}
              </p>
            </div>
            <div className="mt-2 flex items-center justify-between text-xs text-white/60">
              <span>{health?.version ? `v${health.version}` : "checking…"}</span>
              <a
                href="http://localhost:8000/docs"
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 text-white/60 transition-colors hover:text-white/80"
              >
                <BookOpen size={11} /> API
              </a>
            </div>
          </div>
          {storedKey && (
            <button
              onClick={() => {
                clearStoredApiKey();
                window.location.reload();
              }}
              className="mt-2 flex w-full items-center justify-center gap-1.5 rounded-lg px-3 py-2 text-xs font-medium text-white/60 transition-colors hover:bg-white/[0.05] hover:text-white/80"
            >
              <LogOut size={12} /> Sign out
            </button>
          )}
        </div>
      </aside>

      <div className="lg:pl-[252px]">
        <header className="sticky top-0 z-30 border-b border-line bg-white/85 backdrop-blur-xl">
          <div className="mx-auto flex h-16 max-w-[1440px] items-center gap-3 px-4 sm:px-6 lg:px-8">
            <button
              onClick={() => setMobileOpen(true)}
              className="grid h-9 w-9 place-items-center rounded-lg text-ink-500 hover:bg-ink-100 lg:hidden"
              aria-label="Open navigation"
            >
              <Menu size={18} />
            </button>

            <div className="flex min-w-0 items-center gap-1.5 text-xs">
              <span className="hidden text-ink-400 sm:inline">{meta.section}</span>
              <ChevronRight size={13} className="hidden text-ink-200 sm:inline" />
              <span className="truncate font-medium text-ink-600">{meta.title}</span>
            </div>

            <div className="ml-auto flex items-center gap-2">
              <div
                className={cn(
                  "hidden items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ring-1 ring-inset sm:flex",
                  healthy
                    ? "bg-success-50 text-success-700 ring-success-100"
                    : "bg-danger-50 text-danger-700 ring-danger-100",
                )}
              >
                <span className={cn("h-1.5 w-1.5 rounded-full", healthy ? "bg-success-500" : "bg-danger-500")} />
                {healthy ? "Operational" : "Degraded"}
              </div>
              <span className="hidden rounded-md bg-ink-100/80 px-2 py-1 text-xs font-semibold tracking-[0.1em] text-ink-400 md:inline">
                {me?.auth_required ? "KEY" : "DEV"}
              </span>
              <a
                href="http://localhost:8000/docs"
                target="_blank"
                rel="noreferrer"
                className="grid h-9 w-9 place-items-center rounded-lg text-ink-400 transition-colors hover:bg-ink-100 hover:text-ink-700"
                aria-label="Open API reference"
                title="API reference"
              >
                <BookOpen size={16} />
              </a>
              <div className="ml-1 grid h-9 w-9 place-items-center rounded-full bg-gradient-to-br from-ink-700 to-ink-900 text-xs font-semibold text-white ring-2 ring-white">
                {initials}
              </div>
            </div>
          </div>
        </header>

        <main className="mx-auto max-w-[1440px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
          <Suspense fallback={<PageSkeleton />}>
            <Routes>
              <Route path="/" element={<Dashboard />} />
              <Route path="/traces" element={<Traces />} />
              <Route path="/models" element={<Models />} />
              <Route path="/benchmarks" element={<Benchmarks />} />
              <Route path="/compare" element={<Compare />} />
              <Route path="/evaluations" element={<Evaluations />} />
              <Route path="/routing" element={<Routing />} />
              <Route path="/costs" element={<Costs />} />
              <Route path="/failures" element={<Failures />} />
              <Route path="/experiments" element={<Experiments />} />
              <Route path="/governance" element={<Governance />} />
              <Route path="/settings" element={<Settings />} />
            </Routes>
          </Suspense>
        </main>
      </div>
    </div>
  );
}
