import { expect, test } from "@playwright/test";

import { trackPageErrors, useApiKey } from "./helpers";

const routes: Array<[string, string | RegExp]> = [
  ["/", /runs|running well/i],
  ["/traces", "Traces"],
  ["/failures", "Failure detection"],
  ["/compare", "Compare models"],
  ["/evaluations", "Evaluations"],
  ["/benchmarks", "Benchmarks"],
  ["/experiments", "Experiments"],
  ["/routing", "Intelligent routing"],
  ["/costs", "Cost optimization"],
  ["/models", "Model registry"],
  ["/governance", "Governance"],
  ["/settings", "API keys & access"],
];

test("renders every console route from the live API without page errors", async ({ page }) => {
  await useApiKey(page);
  const errors = trackPageErrors(page);

  for (const [path, heading] of routes) {
    await test.step(path, async () => {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1, name: heading, exact: true })).toBeVisible();
      await expect(page.getByText("API unreachable")).toHaveCount(0);
    });
  }

  expect(errors).toEqual([]);
});
