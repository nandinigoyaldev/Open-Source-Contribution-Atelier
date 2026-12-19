import { describe, expect, it } from "vitest";
import { fuzzyMatch } from "../lib/fuzzyMatch";

describe("fuzzyMatch", () => {
  it("matches incomplete words without case sensitivity and returns original indices", () => {
    expect(fuzzyMatch("Open Settings", "oPn StNgS")?.indices).toEqual([
      0, 1, 3, 5, 7, 10, 11, 12,
    ]);
  });

  it("identifies exact prefixes before loose matches", () => {
    expect(fuzzyMatch("Open Settings", "open")?.prefix).toBe(true);
    expect(fuzzyMatch("Reopen Settings", "open")?.prefix).toBe(false);
  });

  it("prefers contiguous and word-boundary matches", () => {
    expect(fuzzyMatch("Settings", "set")!.score).toBeGreaterThan(
      fuzzyMatch("S e t", "set")!.score,
    );
    expect(fuzzyMatch("a b", "b")!.score).toBeGreaterThan(
      fuzzyMatch("axb", "b")!.score,
    );
  });

  it("handles empty and unmatched queries", () => {
    expect(fuzzyMatch("Open Settings", "")).toEqual({
      indices: [],
      score: 0,
      prefix: false,
    });
    expect(fuzzyMatch("Open Settings", "zzz")).toBeNull();
  });

  it("returns deterministic matches for equal scoring paths", () => {
    const result = fuzzyMatch("ab ab", "ab");
    expect(result?.indices).toEqual([0, 1]);
    expect(fuzzyMatch("ab ab", "ab")).toEqual(result);
  });
});
