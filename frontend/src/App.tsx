import { lazy, Suspense, useEffect, useState } from "react";
import { NavLink, Route, Routes, useLocation } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { LogOut, Menu, X } from "lucide-react";
import { ApiError, api, clearStoredApiKey, getStoredApiKey } from "./lib/api";
import { PageSkeleton, cn } from "./components/ui";
import { BrandMark } from "./components/BrandMark";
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

/** The console's own line: from watching agents, to judging models, to setting limits. */
const pages = [
  { to: "/", label: "Network", element: <Dashboard /> },
  { to: "/traces", label: "Traces", element: <Traces /> },
  { to: "/failures", label: "Failures", element: <Failures /> },
  { to: "/compare", label: "Compare", element: <Compare /> },
  { to: "/benchmarks", label: "Benchmarks", element: <Benchmarks /> },
  { to: "/evaluations", label: "Evaluations", element: <Evaluations /> },
  { to: "/experiments", label: "Experiments", element: <Experiments /> },
  { to: "/routing", label: "Routing", element: <Routing /> },
  { to: "/models", label: "Models", element: <Models /> },
  { to: "/costs", label: "Costs", element: <Costs /> },
  { to: "/governance", label: "Governance", element: <Governance /> },
  { to: "/settings", label: "API keys", element: <Settings /> },
];

type CurrentPrincipal = {
  tenant_name: string;
  project_name: string | null;
  auth_required: boolean;
};

function Stops({ vertical = false }: { vertical?: boolean }) {
  return (
    <ul className={cn("relative flex", vertical ? "flex-col" : "justify-between")}>
      {pages.map((page, index) => {
        const first = index === 0;
        const last = index === pages.length - 1;
        return (
          <li key={page.to} className={cn("relative", vertical ? "" : "flex-1")}>
            <span
              aria-hidden
              className={cn(
                "absolute bg-signal",
                vertical ? "left-[17px] w-1.5" : "bottom-[9px] h-1.5",
                vertical ? [first ? "top-1/2" : "top-0", last ? "bottom-1/2" : "bottom-0"] : [first ? "left-1/2" : "left-0", last ? "right-1/2" : "right-0"],
              )}
            />
            <NavLink
              to={page.to}
              end={first}
              className={({ isActive }) =>
                cn(
                  "group relative flex items-center whitespace-nowrap text-white outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-signal",
                  vertical ? "gap-4 py-2.5 pl-2 text-lg" : "flex-col-reverse gap-1.5 pt-1 text-[15px]",
                  isActive ? "font-extrabold" : "font-medium hover:underline hover:underline-offset-4",
                )
              }
            >
              {({ isActive }) => (
                <>
                  <span className="grid h-6 w-6 shrink-0 place-items-center">
                    <span
                      className={cn(
                        "rounded-full border-ink-900 bg-white",
                        isActive ? "h-6 w-6 border-[5px] ring-[3px] ring-white" : "h-3.5 w-3.5 border-[3px] group-hover:h-[18px] group-hover:w-[18px]",
                      )}
                    />
                  </span>
                  {page.label}
                </>
              )}
            </NavLink>
          </li>
        );
      })}
    </ul>
  );
}

export default function App() {
  const location = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  const title = pages.find((page) => page.to === location.pathname)?.label ?? "Console";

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
    setMenuOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    document.title = `${title}, AETHER`;
  }, [title]);

  if (meLoading) return <div className="min-h-screen bg-ink-900" aria-busy="true" aria-label="Loading" />;
  if (meError instanceof ApiError && meError.status === 401) return <SignIn />;

  // The network page is a workspace that fills the window. The others are pages that scroll.
  const workspace = location.pathname === "/";
  const healthy = health?.status === "ok";
  const small = "inline-flex items-center gap-1.5 text-sm text-white hover:underline hover:underline-offset-4";

  return (
    <div className={cn("min-h-screen overflow-x-clip", workspace && "xl:flex xl:h-screen xl:min-h-[700px] xl:flex-col")}>
      <header className="bg-ink-900 text-white">
        <div className={cn("mx-auto px-4 sm:px-6 lg:px-10", !workspace && "max-w-[1520px]")}>
          <div className="flex h-16 items-center gap-3">
            <BrandMark />
            <span className="text-xl font-extrabold tracking-tight">AETHER</span>
            <span className="hidden truncate border-l border-white/30 pl-3 text-sm text-white/85 sm:block">
              {[me?.tenant_name ?? "Local workspace", me?.project_name].filter(Boolean).join(", ")}
            </span>
            <div className="ml-auto flex items-center gap-5">
              <span className="hidden items-center gap-2 text-sm sm:flex">
                <span className={cn("h-2.5 w-2.5 rounded-full", healthy ? "bg-success-300" : "bg-signal")} />
                <span>{healthy ? "Operational" : health ? "Degraded" : "API unreachable"}</span>
              </span>
              <a href="http://localhost:8000/docs" target="_blank" rel="noreferrer" className={cn(small, "hidden sm:inline-flex")}>
                API reference
              </a>
              {getStoredApiKey() && (
                <button
                  onClick={() => {
                    clearStoredApiKey();
                    window.location.reload();
                  }}
                  className={small}
                >
                  <LogOut size={14} aria-hidden /> Sign out
                </button>
              )}
              <button
                onClick={() => setMenuOpen((open) => !open)}
                aria-expanded={menuOpen}
                aria-controls="menu"
                aria-label={menuOpen ? "Close navigation" : "Open navigation"}
                className="grid h-10 w-10 place-items-center bg-signal text-ink-900 xl:hidden"
              >
                {menuOpen ? <X size={20} /> : <Menu size={20} />}
              </button>
            </div>
          </div>
          <nav aria-label="Main" className="-mx-6 hidden pb-5 pt-2 xl:block">
            <Stops />
          </nav>
          {menuOpen && (
            <nav id="menu" aria-label="Main" className="pb-6 xl:hidden">
              <Stops vertical />
            </nav>
          )}
        </div>
      </header>

      <main className={workspace ? "xl:min-h-0 xl:flex-1" : "mx-auto max-w-[1520px] px-4 py-6 sm:px-6 lg:px-10"}>
        <Suspense fallback={<PageSkeleton />}>
          <Routes>
            {pages.map((page) => (
              <Route key={page.to} path={page.to} element={page.element} />
            ))}
          </Routes>
        </Suspense>
      </main>
    </div>
  );
}
