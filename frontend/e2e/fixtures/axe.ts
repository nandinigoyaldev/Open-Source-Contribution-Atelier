import { test as base, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

export interface AxeAllowlistEntry {
  ruleId: string;
  reason: string;
}

export interface CheckA11yOptions {
  /** Optional rule IDs explicitly allowlisted with a reason. */
  allowlist?: AxeAllowlistEntry[];
  /** CSS selector to scope the audit if needed. */
  include?: string;
}

const BLOCKING_IMPACTS = new Set(["serious", "critical"]);

export async function runAxeCheck(page: Page, options: CheckA11yOptions = {}): Promise<void> {
  const { allowlist = [], include } = options;
  const allowedIds = new Set(allowlist.map((entry) => entry.ruleId));

  let builder = new AxeBuilder({ page });
  if (include) {
    builder = builder.include(include);
  }

  const results = await builder.analyze();
  const blocking = results.violations.filter(
    (v) => v.impact && BLOCKING_IMPACTS.has(v.impact) && !allowedIds.has(v.id)
  );

  if (blocking.length > 0) {
    const summary = blocking
      .map(
        (v) =>
          `[${v.impact?.toUpperCase()}] ${v.id}: ${v.help} (${v.nodes.length} node(s)) - ${v.helpUrl}`
      )
      .join("\n");
    expect(blocking, `Blocking accessibility violations found:\n${summary}`).toEqual([]);
  }
}

export interface A11yFixtures {
  checkA11y: (options?: CheckA11yOptions) => Promise<void>;
}

export const test = base.extend<A11yFixtures>({
  checkA11y: async ({ page }, use) => {
    await use((options) => runAxeCheck(page, options));
  },
});

export { expect };
