import { describe, expect, it } from "vitest";
import { contrastRatio, evaluateContrast } from "./colorUtils";

describe("WCAG contrast utilities", () => {
  it("computes 21:1 for #000000 vs #ffffff", () => {
    expect(contrastRatio("#000000", "#ffffff")).toBe(21);
    const result = evaluateContrast("#000000", "#ffffff");
    expect(result.ratio).toBe(21);
    expect(result.aa).toBe(true);
    expect(result.aaa).toBe(true);
  });

  it("computes 1:1 for identical colours", () => {
    expect(contrastRatio("#336699", "#336699")).toBe(1);
    const result = evaluateContrast("#336699", "#336699");
    expect(result.aa).toBe(false);
    expect(result.aaa).toBe(false);
    expect(result.aaLarge).toBe(false);
  });

  it("evaluates mid-gray #767676 on #ffffff as passing AA (4.54:1) but failing AAA", () => {
    const result = evaluateContrast("#767676", "#ffffff");
    expect(result.ratio).toBeGreaterThanOrEqual(4.5);
    expect(result.aa).toBe(true);
    expect(result.aaa).toBe(false);
  });
});
