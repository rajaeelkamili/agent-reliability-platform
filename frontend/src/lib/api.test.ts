import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  ApiError,
  api,
  apiList,
  clearStoredApiKey,
  getStoredApiKey,
  setStoredApiKey,
} from "./api";

function jsonResponse(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
}

describe("stored API key", () => {
  it("round-trips a key through local storage", () => {
    expect(getStoredApiKey()).toBeUndefined();
    setStoredApiKey("aeth_test");
    expect(getStoredApiKey()).toBe("aeth_test");
    clearStoredApiKey();
    expect(getStoredApiKey()).toBeUndefined();
  });

  it("treats an empty stored value as missing", () => {
    window.localStorage.setItem("aether_api_key", "");
    expect(getStoredApiKey()).toBeUndefined();
  });
});

describe("api", () => {
  const fetchMock = vi.fn();

  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("sends the stored key and JSON content type", async () => {
    setStoredApiKey("aeth_stored");
    fetchMock.mockResolvedValue(jsonResponse({ ok: true }));

    await expect(api<{ ok: boolean }>("/traces")).resolves.toEqual({ ok: true });

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/traces");
    expect(init.headers).toMatchObject({
      "Content-Type": "application/json",
      "X-API-Key": "aeth_stored",
    });
  });

  it("omits the key header when no key is available", async () => {
    fetchMock.mockResolvedValue(jsonResponse([]));

    await api("/models");

    const [, init] = fetchMock.mock.calls[0];
    expect(init.headers).not.toHaveProperty("X-API-Key");
  });

  it("prefers a build-time key over the stored one", async () => {
    setStoredApiKey("aeth_stored");
    vi.stubEnv("VITE_AETHER_API_KEY", "aeth_env");
    fetchMock.mockResolvedValue(jsonResponse({}));

    await api("/auth/me");

    const [, init] = fetchMock.mock.calls[0];
    expect(init.headers).toMatchObject({ "X-API-Key": "aeth_env" });
  });

  it("turns an RFC 7807 problem into an ApiError with the server detail", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(
        { title: "Unauthorized", detail: "Invalid or revoked API key", status: 401 },
        401,
        { "content-type": "application/problem+json" },
      ),
    );

    const error = await api("/auth/me").catch((err: unknown) => err);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 401, message: "Invalid or revoked API key" });
  });

  it("falls back to the status text for non-JSON failures", async () => {
    fetchMock.mockResolvedValue(
      new Response("upstream unavailable", {
        status: 503,
        statusText: "Service Unavailable",
        headers: { "content-type": "text/plain" },
      }),
    );

    await expect(api("/health/ready")).rejects.toMatchObject({
      name: "ApiError",
      status: 503,
      message: "upstream unavailable",
    });
  });

  it("unwraps the pagination envelope in apiList", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse({ items: [{ id: "a" }, { id: "b" }], total: 2, limit: 50, offset: 0 }),
    );

    await expect(apiList<{ id: string }>("/traces")).resolves.toEqual([{ id: "a" }, { id: "b" }]);
  });
});
