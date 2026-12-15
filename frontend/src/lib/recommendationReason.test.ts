import { describe, expect, it } from "vitest";
import {
  getRecommendationReasonKey,
  getRecommendationSignal,
} from "./recommendationReason";

describe("getRecommendationSignal", () => {
  it("maps a struggled-quiz reason to the weak topic signal", () => {
    expect(
      getRecommendationSignal(
        "You recently struggled with this quiz. Try reviewing the topic and attempting it again.",
      ),
    ).toBe("weak-quiz-topic");
  });

  it("maps a coding-exercise reason to the weak coding signal", () => {
    expect(
      getRecommendationSignal(
        "You had some trouble with a recent coding exercise. Reviewing this lesson might help.",
      ),
    ).toBe("weak-coding-topic");
  });

  it("maps streak and challenge reasons", () => {
    expect(
      getRecommendationSignal(
        "Keep your streak alive! Complete this quick lesson today.",
      ),
    ).toBe("keep-streak");
    expect(
      getRecommendationSignal(
        "You're doing great! Try testing your skills with this challenge.",
      ),
    ).toBe("ready-for-challenge");
  });

  it("maps the good-first-issue reason", () => {
    expect(
      getRecommendationSignal(
        "You're ready to contribute! Check out this good first issue: Fix typo",
      ),
    ).toBe("ready-to-contribute");
  });

  it("falls back to unknown for empty or unrecognised reasons", () => {
    expect(getRecommendationSignal("")).toBe("unknown");
    expect(getRecommendationSignal("   ")).toBe("unknown");
    expect(getRecommendationSignal(null)).toBe("unknown");
    expect(getRecommendationSignal(undefined)).toBe("unknown");
    expect(getRecommendationSignal("Some brand new backend reason")).toBe(
      "unknown",
    );
  });
});

describe("getRecommendationReasonKey", () => {
  it("returns the translation key for the signal", () => {
    expect(
      getRecommendationReasonKey("Keep your streak alive! Complete this."),
    ).toBe("recommendation.reason.keep-streak");
  });

  it("returns the neutral fallback key without a known signal", () => {
    expect(getRecommendationReasonKey("")).toBe(
      "recommendation.reason.unknown",
    );
    expect(getRecommendationReasonKey(null)).toBe(
      "recommendation.reason.unknown",
    );
  });
});
