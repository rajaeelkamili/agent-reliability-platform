import { expect, test } from "@playwright/test";

import { API_KEY } from "./helpers";

test.describe("console access", () => {
  test.skip(
    process.env.E2E_AUTH_REQUIRED === "false",
    "requires a backend started with AUTH_REQUIRED=true",
  );

  test("rejects an invalid key, then signs in and out with a valid one", async ({ page }) => {
    await page.goto("/");

    await expect(page.getByRole("heading", { name: "Sign in to your workspace" })).toBeVisible();

    await page.getByLabel("API key").fill("aeth_not_a_real_key");
    await page.getByRole("button", { name: "Continue" }).click();
    await expect(page.getByText(/Invalid or revoked API key/i)).toBeVisible();

    await page.getByLabel("API key").fill(API_KEY);
    await page.getByRole("button", { name: "Continue" }).click();

    // SignIn reloads the console after /auth/me succeeds.
    await expect(page.getByRole("heading", { level: 1, name: /runs|running well/i })).toBeVisible();
    await expect(page.getByText("Operational", { exact: true })).toBeVisible();

    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page.getByRole("heading", { name: "Sign in to your workspace" })).toBeVisible();
    await expect
      .poll(() => page.evaluate(() => window.localStorage.getItem("aether_api_key")))
      .toBeNull();
  });
});
