const BASE = "/api/v1";
const STORAGE_KEY = "aether_api_key";

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export function getStoredApiKey(): string | undefined {
  try {
    return window.localStorage.getItem(STORAGE_KEY) || undefined;
  } catch {
    return undefined;
  }
}

export function setStoredApiKey(key: string): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, key);
  } catch {
    /* storage disabled; the key still lives for this session via env */
  }
}

export function clearStoredApiKey(): void {
  try {
    window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    /* ignore */
  }
}

function apiKey(): string | undefined {
  const fromEnv = import.meta.env.VITE_AETHER_API_KEY as string | undefined;
  if (fromEnv) return fromEnv;
  return getStoredApiKey();
}

export type Page<T> = {
  items: T[];
  total: number;
  limit: number;
  offset: number;
};

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const key = apiKey();
  const res = await fetch(`${BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(key ? { "X-API-Key": key } : {}),
      ...(init?.headers || {}),
    },
    ...init,
  });
  if (!res.ok) {
    const contentType = res.headers.get("content-type") || "";
    if (contentType.includes("application/json") || contentType.includes("application/problem+json")) {
      const problem = await res.json().catch(() => null);
      const detail = problem?.detail || problem?.title || problem?.message;
      throw new ApiError(typeof detail === "string" ? detail : res.statusText, res.status);
    }
    const text = await res.text();
    throw new ApiError(text || res.statusText, res.status);
  }
  return res.json() as Promise<T>;
}

/**
 * Fetch a paginated endpoint and return its items. Use this for list queries;
 * the API wraps every list in `{ items, total, limit, offset }`.
 */
export async function apiList<T>(path: string, init?: RequestInit): Promise<T[]> {
  const page = await api<Page<T>>(path, init);
  return page.items;
}
