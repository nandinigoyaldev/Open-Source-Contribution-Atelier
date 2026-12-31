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
});
