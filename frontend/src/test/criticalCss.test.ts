import postcss from "postcss";
import { describe, expect, it } from "vitest";
import { extractCriticalCss } from "../../scripts/critical-css.mjs";

describe("extractCriticalCss", () => {
  it("keeps print-only visibility rules inside the print media query", () => {
    const criticalCss = extractCriticalCss(
      "@media print { body * { visibility: hidden; } }",
      "<main>content</main>",
    );
    const root = postcss.parse(criticalCss);

    expect(root.nodes).toHaveLength(1);
    expect(root.first?.type).toBe("atrule");
    expect(root.first?.toString()).toBe(
      "@media print { body * { visibility: hidden; } }",
    );
  });
});
