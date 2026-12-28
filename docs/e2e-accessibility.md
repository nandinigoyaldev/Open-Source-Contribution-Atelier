# Playwright Accessibility (axe) Checks

All Playwright specs should use the shared `checkA11y` fixture in `frontend/e2e/fixtures/axe.ts` so `serious` and `critical` accessibility regressions fail CI immediately.

## Usage in a New Spec
1. Import `test` and `expect` from `./fixtures/axe` instead of `@playwright/test`.
2. Navigate to the page and wait for load completion.
3. Call `await checkA11y()`.

```ts
import { test } from "./fixtures/axe";

test("my new page is accessible", async ({ page, checkA11y }) => {
  await page.goto("/my-new-page");
  await page.waitForLoadState("networkidle");
  await checkA11y();
});
```

## Allowlisting Existing Violations
Avoid allowlisting new issues. For pre-existing violations that are tracked separately, pass `allowlist` with both `ruleId` and a `reason`:

```ts
await checkA11y({
  allowlist: [{ ruleId: "color-contrast", reason: "Tracked in follow-up UI contrast issue" }],
});
```
