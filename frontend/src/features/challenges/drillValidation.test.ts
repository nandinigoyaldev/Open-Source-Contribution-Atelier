import { describe, expect, it } from "vitest";
import { validateDrill } from "./drillValidation";

const CONFLICT = `<<<<<<< HEAD
function formatUser(name: string) { return name.trim().toUpperCase(); }
=======
function formatUser(name: string, role = "contributor") { return \`\${name} (\${role})\`; }
>>>>>>> feature/user-formatting`;

const SOLUTIONS: Record<string, string> = {
  "merge-conflict-rescue": `function formatUser(name: string, role = "contributor") { return \`\${name.trim().toUpperCase()} (\${role})\`; }`,
  "git-rebase-interactive": "git rebase -i HEAD~3",
  "git-bisect-debug":
    "git bisect start\ngit bisect bad HEAD\ngit bisect good origin/main",
  "git-stash-stack": 'git stash push -m "WIP"\ngit switch main\ngit stash pop',
  "tone-coach-workshop":
    "Thanks for working on this! Could you split the parser into its own function?",
  "a11y-compliance-audit":
    '<button aria-label="Close" class="focus:ring-2">x</button>\n<img src="a.png" alt="Team logo">',
  "submodule-dependency-sync": "git submodule update --init --recursive",
  "pr-diff-ai-summarizer": "Fixes\n- Handle empty input\n- Close the file",
};

describe("validateDrill", () => {
  it.each(Object.entries(SOLUTIONS))(
    "accepts a solution for %s",
    (id, answer) => {
      expect(validateDrill(id, answer)).toBeNull();
    },
  );

  it.each(Object.keys(SOLUTIONS))("rejects an empty answer for %s", (id) => {
    expect(validateDrill(id, "  ")).not.toBeNull();
  });

  it("rejects the untouched merge conflict", () => {
    expect(validateDrill("merge-conflict-rescue", CONFLICT)).toMatch(/markers/);
  });

  it("rejects a conflict resolution that drops the upstream fix", () => {
    const answer = `function formatUser(name: string, role = "x") { return \`\${name} (\${role})\`; }`;
    expect(validateDrill("merge-conflict-rescue", answer)).toMatch(/trim/);
  });

  it("rejects stash commands in the wrong order", () => {
    const answer = "git stash pop\ngit switch main\ngit stash";
    expect(validateDrill("git-stash-stack", answer)).not.toBeNull();
  });

  it("rejects a submodule update without --recursive", () => {
    expect(
      validateDrill("submodule-dependency-sync", "git submodule update --init"),
    ).not.toBeNull();
  });

  it("rejects an image without alt text", () => {
    const answer =
      '<button aria-label="Close" class="focus:ring-2">x</button><img src="a.png">';
    expect(validateDrill("a11y-compliance-audit", answer)).toMatch(/alt/);
  });

  it("accepts spaces inside the role interpolation", () => {
    const answer = SOLUTIONS["merge-conflict-rescue"].replace(
      "${role}",
      "${ role }",
    );
    expect(validateDrill("merge-conflict-rescue", answer)).toBeNull();
  });

  it.each([
    [".icon-button:focus-visible { outline: 2px solid blue; }", true],
    ["button:focus { box-shadow: 0 0 0 2px blue; }", true],
    ["button:focus { outline: none; }", false],
    ["button:focus { outline: 0px solid blue; }", false],
    ["button:focus { outline-width: 0; }", false],
    [
      "button { outline: none; } .unrelated:focus { outline: 2px solid blue; }",
      false,
    ],
    [".card button:focus { outline: 2px solid blue; }", true],
    ["a:focus, *:focus-visible { outline: 3px solid; }", true],
    ["button:focus { outline: 2px solid rgb(255, 0, 0); }", true],
    ["button:focus { outline: 2px solid blue; outline: none; }", false],
    ["button:focus { outline: none; outline: 2px solid blue; }", true],
    ["button:focus { outline: 2px solid blue; outline-width: 0; }", false],
    [
      "button:focus { outline: 2px solid blue !important; outline: none; }",
      true,
    ],
    ["button:focus { border: 1px solid blue; border-top: none; }", true],
  ])("checks the CSS focus rule %s", (rule, accepted) => {
    const markup =
      '<button class="icon-button" aria-label="Close">x</button>\n<img src="a.png" alt="Team logo">';
    const result = validateDrill("a11y-compliance-audit", `${markup}\n${rule}`);
    expect(result === null).toBe(accepted);
  });

  it("rejects a drill it has no check for", () => {
    expect(validateDrill("unknown-drill", "anything")).not.toBeNull();
  });
});
