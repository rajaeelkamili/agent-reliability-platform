import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

import { useApiKey } from "./helpers";

const routes = ["/", "/traces", "/failures", "/compare", "/evaluations", "/benchmarks", "/experiments", "/routing", "/costs", "/models", "/governance", "/settings"];

for (const route of routes) {
  test(`${route} is accessible and fits a phone`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await useApiKey(page);
    await page.goto(route);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForLoadState("networkidle");

    const { violations } = await new AxeBuilder({ page }).analyze();
    expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);

    await page.setViewportSize({ width: 375, height: 812 });
    const overflow = () => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    await expect.poll(overflow).toBeLessThanOrEqual(0);
  });
}
