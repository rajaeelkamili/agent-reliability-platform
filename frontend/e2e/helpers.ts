import type { Page } from "@playwright/test";

/** Key issued by the backend under test. Compose/CI set E2E_API_KEY. */
export const API_KEY = process.env.E2E_API_KEY ?? "dev-admin-key-change-me";

/** The auth spec only runs when the backend enforces keys. */
export const AUTH_ENFORCED = process.env.E2E_AUTH_REQUIRED !== "false";

/**
 * Seed the key before the app boots. App.tsx reads localStorage on mount, and
 * addInitScript runs before any page script on every navigation.
 */
export async function useApiKey(page: Page, key = API_KEY): Promise<void> {
  await page.addInitScript((value) => {
    window.localStorage.setItem("aether_api_key", value);
  }, key);
}

/** Collect uncaught exceptions so a spec can fail on a broken page. */
export function trackPageErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  return errors;
}
