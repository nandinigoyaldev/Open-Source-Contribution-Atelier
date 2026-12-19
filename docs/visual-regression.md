# Pricing Page Visual Regression Tests

`frontend/e2e/pricing-visual.spec.ts` asserts Playwright screenshot baselines for `/pricing` across:
- **Viewports:** `desktop` (`1280x800`), `mobile` (`390x844`)
- **Themes:** `light`, `dark`

## Generate or Update Baselines
```bash
cd frontend
npx playwright test e2e/pricing-visual.spec.ts --update-snapshots
```

## Review Failure Diffs
When a visual check fails, Playwright writes expected, actual, and diff PNGs under `test-results/` and attaches them to the HTML report (`npx playwright show-report`).

## Dynamic Value Masking
Elements marked with `data-testid="plan-price"` or `data-dynamic-price="true"` are masked automatically so config-driven pricing changes do not cause noisy layout diffs.
