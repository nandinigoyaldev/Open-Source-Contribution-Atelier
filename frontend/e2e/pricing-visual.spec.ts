import { expect, test } from "@playwright/test";
import { applyTheme, mockPricingFixtures } from "./fixtures/pricing";

const VIEWPORTS = [
  { name: "desktop", width: 1280, height: 800 },
  { name: "mobile", width: 390, height: 844 },
] as const;

const THEMES = ["light", "dark"] as const;

test.describe("Pricing page visual regression", () => {
  for (const viewport of VIEWPORTS) {
    for (const theme of THEMES) {
      test(`matches baseline for ${viewport.name} - ${theme}`, async ({ page }) => {
        await page.setViewportSize({ width: viewport.width, height: viewport.height });
        await applyTheme(page, theme);
        await mockPricingFixtures(page);

        await page.goto("/pricing");
        await page.waitForLoadState("networkidle");

        // Mask dynamic config-driven values (prices/currencies/badges) to avoid flaky diffs
        const dynamicPriceMasks = [
          page.locator("[data-testid=\"plan-price\"]"),
          page.locator("[data-dynamic-price=\"true\"]"),
        ];

        await expect(page).toHaveScreenshot(`pricing-${viewport.name}-${theme}.png`, {
          fullPage: true,
          animations: "disabled",
          mask: dynamicPriceMasks,
          maxDiffPixelRatio: 0.01,
        });
      });
    }
  }
});
