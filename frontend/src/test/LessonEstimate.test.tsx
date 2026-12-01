import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { LessonEstimateBadge } from "../components/LessonEstimateBadge";
import {
  ADVANCED_SCORE,
  CHALLENGE_MINUTES,
  INTERMEDIATE_SCORE,
  calculateLessonDifficulty,
  countCodeTokens,
  countCodingChallenges,
  countSyllables,
  estimateLessonTime,
  fleschKincaidGrade,
  formatLessonEstimate,
  splitProseAndCode,
} from "../lib/readingTime";

const SHORT_LESSON = [
  "# What is a fork?",
  "",
  "A fork is your own copy of a project. You can change it and no one else is hurt.",
  "",
  "- Find the project.",
  "- Click the Fork button.",
  "- Wait for your copy.",
].join("\n");

const MEDIUM_LESSON = [
  "# Keeping a branch up to date",
  "",
  "Before you open a pull request, update your branch with the latest changes from the upstream repository. This keeps the history easy to follow and makes the review considerably faster for the maintainers.",
  "",
  "Reviewers usually wait until the automated checks have finished. If a check fails, read the pipeline log carefully, fix the problem and push another commit to the same branch.",
  "",
  "```bash",
  "git fetch upstream",
  "git rebase upstream/main",
  "```",
].join("\n");

const CODE_DENSE_LESSON = [
  "# Interactive rebase and conflict resolution",
  "",
  "Rewriting published history requires coordinating with collaborators, because rebasing replaces the original commits with reconstructed equivalents.",
  "",
  "```bash",
  "git fetch upstream",
  "git rebase --interactive upstream/main",
  "git status --short",
  "git add src/components/Header.tsx",
  "GIT_EDITOR=true git rebase --continue",
  "git log --oneline --graph --decorate -n 10",
  "git push --force-with-lease origin feature/header",
  "```",
  "",
  "```js",
  "export function resolve(ours, theirs) {",
  "  return ours.length >= theirs.length ? ours : theirs;",
  "}",
  "```",
].join("\n");

describe("estimateLessonTime", () => {
  it("adds five minutes per coding challenge to the reading time", () => {
    expect(CHALLENGE_MINUTES).toBe(5);
    expect(estimateLessonTime({ wordCount: 450, challengeCount: 2 })).toEqual({
      readingMinutes: 3,
      challengeCount: 2,
      challengeMinutes: 10,
      totalMinutes: 13,
    });
  });

  it("counts the words of the markdown when no word count is given", () => {
    const estimate = estimateLessonTime({ markdown: "word ".repeat(250) });
    expect(estimate.readingMinutes).toBe(2);
    expect(estimate.totalMinutes).toBe(2);
  });

  it("never goes below one minute and ignores a bad challenge count", () => {
    expect(estimateLessonTime({}).totalMinutes).toBe(1);
    expect(estimateLessonTime({ challengeCount: -3 }).totalMinutes).toBe(1);
    expect(estimateLessonTime({ challengeCount: NaN }).totalMinutes).toBe(1);
    expect(estimateLessonTime({ challengeCount: 1.9 }).challengeMinutes).toBe(
      5,
    );
  });
});

describe("formatLessonEstimate", () => {
  it("keeps the plain reading time when there are no challenges", () => {
    expect(formatLessonEstimate(estimateLessonTime({ wordCount: 450 }))).toBe(
      "3 min read",
    );
  });

  it("shows the total and how it is made up when there are challenges", () => {
    expect(
      formatLessonEstimate(
        estimateLessonTime({ wordCount: 450, challengeCount: 1 }),
      ),
    ).toBe("8 min: 3 min read + 1 challenge");
    expect(
      formatLessonEstimate(
        estimateLessonTime({ wordCount: 450, challengeCount: 2 }),
      ),
    ).toBe("13 min: 3 min read + 2 challenges");
  });
});

describe("countCodingChallenges", () => {
  it("counts command exercises and code exercises but not quizzes", () => {
    expect(countCodingChallenges(null)).toBe(0);
    expect(countCodingChallenges({})).toBe(0);
    expect(countCodingChallenges({ exercises: [], expected: "  " })).toBe(0);
    expect(countCodingChallenges({ expected: "git status" })).toBe(1);
    expect(
      countCodingChallenges({ exercises: [{}, {}], expected: "git status" }),
    ).toBe(2);
    expect(
      countCodingChallenges({
        exercises: [{}],
        pythonExercise: { starterCode: "" },
        debugExercise: { starterCode: "" },
        conflictScenario: {},
        quizzes: [{}, {}],
      } as Parameters<typeof countCodingChallenges>[0]),
    ).toBe(4);
  });
});

describe("splitProseAndCode", () => {
  it("keeps fenced and inline code out of the prose", () => {
    const { prose, code } = splitProseAndCode(
      [
        "# Title",
        "",
        "Read the [guide](https://x.test/a) and run `git status` now.",
        "Second line.",
        "",
        "```bash",
        "git commit -m start",
        "```",
        "",
        "- item one",
        "<!-- note -->",
        "![diagram](x.png)",
      ].join("\n"),
    );

    expect(prose.map((unit) => unit.replace(/\s+/g, " "))).toEqual([
      "Title",
      "Read the guide and run now. Second line.",
      "item one",
    ]);
    expect(code).toBe("git status\ngit commit -m start");
  });
});

describe("readability helpers", () => {
  it("counts syllables well enough for the formula", () => {
    expect(countSyllables("cat")).toBe(1);
    expect(countSyllables("open")).toBe(2);
    expect(countSyllables("merge")).toBe(1);
    expect(countSyllables("contribution")).toBe(4);
    expect(countSyllables("repository")).toBe(5);
  });

  it("applies the Flesch-Kincaid grade formula", () => {
    // 6 words, 1 sentence, 6 syllables: 0.39 * 6 + 11.8 * 1 - 15.59
    expect(fleschKincaidGrade(["The cat sat on the mat."])).toBeCloseTo(
      -1.45,
      2,
    );
    expect(fleschKincaidGrade([])).toBe(0);
  });

  it("counts code tokens", () => {
    expect(countCodeTokens("git commit -m start")).toBe(5);
    expect(countCodeTokens("a = b + 1;")).toBe(6);
    expect(countCodeTokens("")).toBe(0);
  });
});

describe("calculateLessonDifficulty", () => {
  it("rates a short plain lesson as beginner", () => {
    const difficulty = calculateLessonDifficulty(SHORT_LESSON);
    expect(difficulty?.level).toBe("beginner");
    expect(difficulty?.codeDensity).toBe(0);
    expect(difficulty?.score).toBeLessThan(INTERMEDIATE_SCORE);
  });

  it("rates a medium lesson with some code as intermediate", () => {
    const difficulty = calculateLessonDifficulty(MEDIUM_LESSON);
    expect(difficulty?.level).toBe("intermediate");
    expect(difficulty?.score).toBeGreaterThanOrEqual(INTERMEDIATE_SCORE);
    expect(difficulty?.score).toBeLessThan(ADVANCED_SCORE);
  });

  it("rates a code-dense lesson with hard prose as advanced", () => {
    const difficulty = calculateLessonDifficulty(CODE_DENSE_LESSON);
    expect(difficulty?.level).toBe("advanced");
    expect(difficulty?.codeDensity).toBeGreaterThan(0.5);
    expect(difficulty?.score).toBeGreaterThanOrEqual(ADVANCED_SCORE);
  });

  it("does not read code blocks as prose", () => {
    const plain = calculateLessonDifficulty(SHORT_LESSON)!;
    const withCode = calculateLessonDifficulty(
      `${SHORT_LESSON}\n\n\`\`\`bash\n${"git status --short\n".repeat(10)}\`\`\``,
    )!;

    expect(withCode.proseWords).toBe(plain.proseWords);
    expect(withCode.gradeLevel).toBe(plain.gradeLevel);
    expect(withCode.codeTokens).toBeGreaterThan(0);
    expect(withCode.score).toBeGreaterThan(plain.score);
  });

  it("returns null when there is nothing to measure", () => {
    expect(calculateLessonDifficulty("")).toBeNull();
    expect(calculateLessonDifficulty(undefined)).toBeNull();
    expect(calculateLessonDifficulty("  \n# \n---")).toBeNull();
  });
});

describe("LessonEstimateBadge", () => {
  afterEach(cleanup);

  it("shows the calculated time and the difficulty meter", () => {
    render(<LessonEstimateBadge markdown={SHORT_LESSON} />);

    expect(screen.getByTestId("lesson-estimate-time")).toHaveTextContent(
      "1 min read",
    );
    const meter = screen.getByRole("meter", { name: "Content difficulty" });
    expect(meter).toHaveAttribute("aria-valuenow", "1");
    expect(meter).toHaveAttribute("aria-valuemax", "3");
    expect(meter).toHaveAttribute("aria-valuetext", "Beginner");
    expect(meter.querySelectorAll('[data-filled="true"]')).toHaveLength(1);
    expect(screen.getByText("Content: Beginner")).toBeInTheDocument();
  });

  it("adds the challenge time and fills the meter for a hard lesson", () => {
    render(
      <LessonEstimateBadge markdown={CODE_DENSE_LESSON} challengeCount={2} />,
    );

    expect(screen.getByTestId("lesson-estimate-time")).toHaveTextContent(
      "11 min: 1 min read + 2 challenges",
    );
    const meter = screen.getByRole("meter", { name: "Content difficulty" });
    expect(meter).toHaveAttribute("aria-valuenow", "3");
    expect(meter.querySelectorAll('[data-filled="true"]')).toHaveLength(3);
    expect(screen.getByText("Content: Advanced")).toBeInTheDocument();
  });

  it("uses the word count it is given and has a clock icon", () => {
    render(<LessonEstimateBadge markdown={MEDIUM_LESSON} wordCount={900} />);

    const time = screen.getByTestId("lesson-estimate-time");
    expect(time).toHaveTextContent("5 min read");
    expect(time.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
    expect(screen.getByText("Content: Intermediate")).toBeInTheDocument();
  });

  it("prefers the completion time set by the author", () => {
    render(
      <LessonEstimateBadge
        markdown={SHORT_LESSON}
        challengeCount={3}
        authorMinutes={8}
      />,
    );

    expect(screen.getByTestId("lesson-estimate-time")).toHaveTextContent(
      "8 min to complete",
    );
    expect(screen.queryByText(/min read/)).not.toBeInTheDocument();
  });

  it("leaves the meter out until the lesson has text", () => {
    render(<LessonEstimateBadge />);

    const badge = screen.getByTestId("lesson-estimate-badge");
    expect(within(badge).getByText("1 min read")).toBeInTheDocument();
    expect(screen.queryByRole("meter")).not.toBeInTheDocument();
  });
});
