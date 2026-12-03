import { useState, type FormEvent } from "react";
import { ArrowRight, KeyRound, ShieldCheck } from "lucide-react";
import { api, clearStoredApiKey, setStoredApiKey } from "../lib/api";
import { Button, cn } from "./ui";

export default function SignIn() {
  const [key, setKey] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const trimmed = key.trim();
    if (!trimmed || busy) return;
    setBusy(true);
    setError(null);
    setStoredApiKey(trimmed);
    try {
      await api("/auth/me");
      window.location.reload();
    } catch (err) {
      clearStoredApiKey();
      setError(err instanceof Error ? err.message : "That API key was rejected.");
      setBusy(false);
    }
  }

  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-ink-950 px-4 py-12">
      <div className="pointer-events-none absolute inset-0 grid-noise opacity-50" />
      <div className="pointer-events-none absolute -left-40 -top-40 h-[34rem] w-[34rem] rounded-full bg-[radial-gradient(circle,rgba(108,92,247,0.35),transparent_65%)]" />
      <div className="pointer-events-none absolute -bottom-52 right-0 h-[38rem] w-[38rem] rounded-full bg-[radial-gradient(circle,rgba(56,189,248,0.18),transparent_65%)]" />

      <div className="relative grid w-full max-w-4xl overflow-hidden rounded-3xl border border-white/10 bg-white/[0.03] shadow-2xl backdrop-blur-xl lg:grid-cols-[1.1fr_1fr]">
        <div className="hidden flex-col justify-between p-10 lg:flex">
          <div className="flex items-center gap-3">
            <div className="grid h-10 w-10 place-items-center rounded-xl bg-gradient-to-br from-accent-400 to-accent-600 shadow-glow">
              <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" aria-hidden>
                <path d="M12 3.5 20.5 20h-3.8L12 9.9 7.3 20H3.5L12 3.5Z" fill="white" />
                <path d="M8.7 14.7h6.6" stroke="white" strokeWidth="2" strokeLinecap="round" />
              </svg>
            </div>
            <div>
              <p className="text-sm font-bold tracking-[0.16em] text-white">AETHER</p>
              <p className="text-[10px] font-medium uppercase tracking-[0.14em] text-white/35">
                Agent reliability
              </p>
            </div>
          </div>

          <div className="space-y-6">
            <h1 className="text-3xl font-semibold leading-tight tracking-tight text-white">
              Reliability, evaluation and cost control for production agents.
            </h1>
            <p className="max-w-sm text-sm leading-relaxed text-white/45">
              Sign in with a scoped API key. Scopes decide whether you can ingest traces, read
              telemetry, or administer the workspace.
            </p>
            <div className="space-y-3">
              {[
                { icon: ShieldCheck, label: "Tenant-isolated by design" },
                { icon: KeyRound, label: "Scoped keys: ingest, read, admin" },
              ].map(({ icon: Icon, label }) => (
                <div key={label} className="flex items-center gap-3 text-xs text-white/55">
                  <span className="grid h-7 w-7 place-items-center rounded-lg bg-white/[0.06] text-accent-300 ring-1 ring-inset ring-white/10">
                    <Icon size={14} />
                  </span>
                  {label}
                </div>
              ))}
            </div>
          </div>

          <p className="text-[10px] uppercase tracking-[0.18em] text-white/25">
            Observability · Evaluation · Governance
          </p>
        </div>

        <div className="bg-white p-8 sm:p-10">
          <div className="mb-8 lg:hidden">
            <div className="grid h-10 w-10 place-items-center rounded-xl bg-gradient-to-br from-accent-500 to-accent-700">
              <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" aria-hidden>
                <path d="M12 3.5 20.5 20h-3.8L12 9.9 7.3 20H3.5L12 3.5Z" fill="white" />
                <path d="M8.7 14.7h6.6" stroke="white" strokeWidth="2" strokeLinecap="round" />
              </svg>
            </div>
          </div>

          <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-accent-600">
            Console access
          </p>
          <h2 className="mt-2 text-2xl font-semibold tracking-tight text-ink-900">
            Sign in to your workspace
          </h2>
          <p className="mt-1.5 text-sm leading-relaxed text-ink-400">
            Paste an API key issued for this tenant. It stays in this browser.
          </p>

          <form onSubmit={submit} className="mt-7 space-y-4">
            <div>
              <label htmlFor="api-key" className="mb-1.5 block text-xs font-medium text-ink-600">
                API key
              </label>
              <div className="relative">
                <KeyRound
                  size={16}
                  className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-300"
                />
                <input
                  id="api-key"
                  type="password"
                  autoComplete="off"
                  spellCheck={false}
                  autoFocus
                  value={key}
                  onChange={(event) => setKey(event.target.value)}
                  placeholder="aeth_…"
                  className="field h-11 pl-10 font-mono text-[13px]"
                />
              </div>
            </div>

            {error && (
              <div className="rounded-xl border border-danger-100 bg-danger-50 px-3.5 py-2.5 text-xs text-danger-700">
                {error}
              </div>
            )}

            <Button type="submit" loading={busy} disabled={!key.trim()} className="h-11 w-full">
              Continue
              {!busy && <ArrowRight size={15} />}
            </Button>
          </form>

          <div className={cn("mt-6 rounded-xl bg-surface-subtle px-3.5 py-3 text-[11px] leading-relaxed text-ink-400")}>
            Local development can run with <span className="font-mono text-ink-600">AUTH_REQUIRED=false</span>;
            the console then opens without a key. Use the bootstrap key when auth is enabled.
          </div>

          <p className="mt-6 text-center text-[10px] text-ink-300">
            Keys are never written to server logs or stored in plaintext server-side.
          </p>
        </div>
      </div>
    </div>
  );
}
