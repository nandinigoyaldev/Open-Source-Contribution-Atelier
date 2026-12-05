import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, it, expect } from "vitest";

const css = readFileSync(resolve(__dirname, "../styles.css"), "utf8");

/** Every `selectors { declarations }` block, with nested @media blocks flattened. */
function rules(source: string): { selector: string; body: string }[] {
  const found: { selector: string; body: string }[] = [];
  const pattern = /([^{}]+)\{([^{}]*)\}/g;
  let match: RegExpExecArray | null;
  while ((match = pattern.exec(source))) {
    found.push({
      selector: match[1].replace(/\/\*[\s\S]*?\*\//g, "").trim(),
      body: match[2],
    });
  }
  return found;
}

describe("global layout rules in styles.css", () => {
  it("does not centre, re-space or resize every flex row through a utility-class selector", () => {
    const offenders = rules(css).filter(
      ({ selector, body }) =>
        /\.flex\.gap-\d/.test(selector) &&
        /(justify-content|gap|flex-direction|flex-wrap|min-width|width)\s*:[^;]*!important/.test(
          body,
        ),
    );

    expect(offenders.map((o) => o.selector)).toEqual([]);
  });

  it("keeps the named button-row classes", () => {
    const selectors = rules(css).map((r) => r.selector);
    expect(selectors.some((s) => s.includes(".button-group"))).toBe(true);
  });
});
