import { useState, type FormEvent } from "react";
import { ArrowRight, KeyRound } from "lucide-react";
import { api, clearStoredApiKey, setStoredApiKey } from "../lib/api";
import { BrandMark } from "./BrandMark";
import { Button } from "./ui";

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
    <div className="grid min-h-screen bg-white lg:grid-cols-[1.15fr_1fr]">
      <div className="flex flex-col justify-between gap-10 overflow-hidden bg-ink-900 px-6 py-8 text-white sm:px-12 lg:py-12">
        <div className="flex items-center gap-3">
          <BrandMark size={40} />
          <span className="text-2xl font-extrabold tracking-tight">AETHER</span>
        </div>
        <svg viewBox="0 0 600 250" aria-hidden className="hidden w-[112%] lg:block" fill="none" strokeLinejoin="round">
          <g strokeWidth="13">
            <path d="M0 40H150L226 116H352L428 40H600" stroke="#3a8cc6" />
            <path d="M0 130H600" stroke="#f2b705" />
            <path d="M0 220H150L226 144H352L428 220H600" stroke="#4fae7b" />
          </g>
          <g fill="#fff" stroke="#14213b" strokeWidth="6">
            <circle cx="80" cy="40" r="13" />
            <circle cx="80" cy="130" r="13" />
            <circle cx="80" cy="220" r="13" />
            <circle cx="500" cy="40" r="13" />
            <circle cx="500" cy="130" r="13" />
            <circle cx="500" cy="220" r="13" />
            <rect x="273" y="92" width="32" height="76" rx="16" />
          </g>
        </svg>
        <p className="max-w-[18ch] text-3xl font-extrabold leading-[1.08] tracking-tight sm:text-5xl">
          See where your agents stop.
        </p>
      </div>

      <main className="flex items-center px-6 py-10 sm:px-12">
        <div className="w-full max-w-md">
          <h1 className="text-3xl font-extrabold tracking-tight text-ink-900">Sign in to your workspace</h1>
          <p className="mt-2 text-base text-ink-500">Paste an API key issued for this workspace. It stays in this browser.</p>

          <form onSubmit={submit} className="mt-7 space-y-5">
            <div>
              <label htmlFor="api-key" className="mb-1.5 block text-sm font-semibold text-ink-800">
                API key
              </label>
              <div className="relative">
                <KeyRound
                  size={16}
                  className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-400"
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
              <div className="rounded-xl border border-danger-100 bg-danger-50 px-3.5 py-2.5 text-sm text-danger-700" role="alert">
                {error}
              </div>
            )}

            <Button type="submit" variant="accent" loading={busy} disabled={!key.trim()} className="h-11 w-full">
              Continue
              {!busy && <ArrowRight size={15} />}
            </Button>
          </form>

          <p className="mt-6 border-t border-line pt-4 text-sm leading-relaxed text-ink-500">
            On a local server you can use the bootstrap key, or turn keys off with{" "}
            <code className="font-mono text-ink-700">AUTH_REQUIRED=false</code>.
          </p>
        </div>
      </main>
    </div>
  );
}
