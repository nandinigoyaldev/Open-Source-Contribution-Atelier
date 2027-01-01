import { describe, expect, it } from "vitest";
import { lessonStepTitles } from "./lessonSteps";

describe("lessonStepTitles", () => {
  it("lists the introduction and each second-level section", () => {
    const markdown = [
      "# Title",
      "## Setup",
      "```md",
      "## Not a section",
      "```",
      "### Detail",
      "## Practice ##",
    ].join("\r\n");

    expect(lessonStepTitles(markdown)).toEqual([
      "Introduction",
      "Setup",
      "Practice",
    ]);
  });

  it("uses third-level sections when there are no second-level ones", () => {
    expect(lessonStepTitles("### Setup\n\nText\n\n### Practice")).toEqual([
      "Introduction",
      "Setup",
      "Practice",
    ]);
  });
});
