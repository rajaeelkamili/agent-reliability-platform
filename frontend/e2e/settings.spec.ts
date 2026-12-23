import { expect, test } from "@playwright/test";

import { useApiKey } from "./helpers";

test("creates a scoped key once, then revokes it", async ({ page }) => {
  await useApiKey(page);
  await page.goto("/settings");
  await expect(page.getByRole("heading", { name: "API keys & access" })).toBeVisible();

  const label = `e2e-${Date.now()}`;
  await page.getByLabel("Label").fill(label);
  await page.getByRole("button", { name: /^ingest/ }).click();
  await page.getByRole("button", { name: "Create key" }).click();

  // The raw secret is shown exactly once, in the confirmation panel.
  await expect(page.getByText("Copy this key now")).toBeVisible();
  await expect(page.locator("code", { hasText: "aeth_" })).toBeVisible();

  const row = page.getByRole("row", { name: new RegExp(label) });
  await expect(row).toBeVisible();
  await expect(row.getByText("Active", { exact: true })).toBeVisible();
  await expect(row.getByText("ingest", { exact: true })).toBeVisible();

  page.on("dialog", (dialog) => dialog.accept());
  await row.getByTitle("Revoke key").click();
  await expect(row.getByText("Revoked", { exact: true })).toBeVisible();
  await expect(row.getByTitle("Rotate key")).toBeDisabled();
});
