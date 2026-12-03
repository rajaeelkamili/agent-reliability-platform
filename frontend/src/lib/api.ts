const BASE = "/api/v1";

function apiKey(): string | undefined {
  const fromEnv = import.meta.env.VITE_AETHER_API_KEY as string | undefined;
  if (fromEnv) return fromEnv;
  try {
    return window.localStorage.getItem("aether_api_key") || undefined;
  } catch {
    return undefined;
  }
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
    if (contentType.includes("application/problem+json")) {
      const problem = await res.json();
      throw new Error(problem.detail || problem.title || res.statusText);
    }
    const text = await res.text();
    throw new Error(text || res.statusText);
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
