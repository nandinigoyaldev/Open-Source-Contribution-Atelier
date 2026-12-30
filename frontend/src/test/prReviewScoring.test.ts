import { describe, expect, it } from "vitest";
import {
  calculateRoundScore,
  calculateTotalScore,
  type RoundResult,
} from "../lib/prReviewScoring";

describe("prReviewScoring", () => {
  it("awards 100 base points plus speed bonus for fast correct answers", () => {
    expect(calculateRoundScore(true, 0)).toBe(150);
    expect(calculateRoundScore(true, 10)).toBe(140);
    expect(calculateRoundScore(true, 50)).toBe(100);
    expect(calculateRoundScore(true, 120)).toBe(100);
  });

  it("awards 0 points for incorrect answers regardless of time", () => {
    expect(calculateRoundScore(false, 2)).toBe(0);
    expect(calculateRoundScore(false, 60)).toBe(0);
  });

  it("sums total score across multiple rounds", () => {
    const results: RoundResult[] = [
      {
        levelId: 1,
        title: "Round 1",
        elapsedSeconds: 10,
        correct: true,
        expectedAction: "request_changes",
        chosenAction: "request_changes",
        missedFinding: null,
      },
      {
        levelId: 2,
        title: "Round 2",
        elapsedSeconds: 5,
        correct: false,
        expectedAction: "approve",
        chosenAction: "comment",
        missedFinding: "Missed optimization",
      },
    ];
    expect(calculateTotalScore(results)).toBe(140);
  });
});
