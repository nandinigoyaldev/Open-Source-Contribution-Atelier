import { test } from "./fixtures/axe";

const PAGES = [
  { name: "sandbox", path: "/sandbox" },
  { name: "shop", path: "/shop" },
  { name: "community", path: "/community" },
];

test.describe("Accessibility conformance (axe)", () => {
  for (const { name, path } of PAGES) {
    test(`${name} page has no serious or critical axe violations`, async ({ page, checkA11y }) => {
      await page.goto(path);
      await page.waitForLoadState("networkidle");
      await checkA11y({
        // Add any temporary known violations here with a clear reason and tracking issue:
        // allowlist: [{ ruleId: "color-contrast", reason: "Tracked in #XXXX" }],
        allowlist: [],
      });
    });
  }
});
