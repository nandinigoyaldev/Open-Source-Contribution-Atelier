/**
 * Checks for Quick Drill answers. Each check returns a message explaining what
 * is still missing, or null when the answer completes the drill.
 */
type DrillCheck = (answer: string) => string | null;

/** Command answers as trimmed lines, without prompts, comments or blank lines. */
function commandLines(answer: string): string[] {
  return answer
    .split(/\r?\n|&&|;/)
    .map((line) =>
      line
        .trim()
        .replace(/^\$\s*/, "")
        .replace(/\s+/g, " "),
    )
    .filter((line) => line && !line.startsWith("#"));
}

/** True when each pattern matches a command, in the order given. */
function hasCommandsInOrder(answer: string, patterns: RegExp[]): boolean {
  let next = 0;
  for (const line of commandLines(answer)) {
    if (next < patterns.length && patterns[next].test(line)) next += 1;
  }
  return next === patterns.length;
}

const checkMergeConflict: DrillCheck = (answer) => {
  if (/^\s*(<{7}|={7}|>{7})/m.test(answer)) {
    return "Conflict markers are still in the code.";
  }
  const declarations = answer.match(/function\s+formatUser\s*\(/g) ?? [];
  if (declarations.length !== 1) {
    return "Keep exactly one formatUser function.";
  }
  if (!/\.trim\(\)/.test(answer) || !/\.toUpperCase\(\)/.test(answer)) {
    return "The upstream trim() and toUpperCase() fix is missing.";
  }
  if (
    !/formatUser\s*\([^)]*\brole\b/.test(answer) ||
    !/\$\{\s*role\s*\}/.test(answer)
  ) {
    return "The feature branch role parameter is missing from the result.";
  }
  return null;
};

const checkRebase: DrillCheck = (answer) =>
  hasCommandsInOrder(answer, [/^git rebase (-i|--interactive) HEAD~3$/])
    ? null
    : "Enter the interactive rebase command for the last 3 commits.";

const checkBisect: DrillCheck = (answer) =>
  hasCommandsInOrder(answer, [/^git bisect start$/]) &&
  hasCommandsInOrder(answer, [/^git bisect bad( HEAD)?$/]) &&
  hasCommandsInOrder(answer, [/^git bisect good origin\/main$/])
    ? null
    : "Start the bisect, mark HEAD as bad and origin/main as good.";

const checkStash: DrillCheck = (answer) =>
  hasCommandsInOrder(answer, [
    /^git stash( push\b.*)?$/,
    /^git (switch|checkout) main$/,
    /^git stash pop\b/,
  ])
    ? null
    : "Stash your work, switch to main, then pop the stash, in that order.";

const checkToneCoach: DrillCheck = (answer) => {
  if (answer.trim().length < 40) {
    return "Write a fuller reply of at least 40 characters.";
  }
  if (!/\b(thanks|thank you|great|nice|good|appreciate)\b/i.test(answer)) {
    return "Acknowledge the contributor's effort.";
  }
  if (
    !/\b(could|consider|suggest|what if|how about|would you|can we|let's)\b/i.test(
      answer,
    )
  ) {
    return "Suggest a concrete change, for example with 'could you' or 'consider'.";
  }
  return null;
};

/** A Tailwind focus utility, or a CSS :focus rule that draws something. */
function hasFocusStyle(answer: string): boolean {
  if (/(?<!:)\bfocus(-visible)?:[a-z]+-/.test(answer)) return true;
  const rules = answer.match(/:focus(-visible)?\b[^{}]*\{[^}]*\}/g) ?? [];
  return rules.some((rule) =>
    /\b(outline|box-shadow|border)[a-z-]*\s*:(?!\s*(none|0)\s*[;}!])/.test(
      rule,
    ),
  );
}

const checkAccessibility: DrillCheck = (answer) => {
  const buttons = answer.match(/<button\b[^>]*>/gi) ?? [];
  const images = answer.match(/<img\b[^>]*>/gi) ?? [];
  if (!buttons.length || !images.length) {
    return "Keep the button and the image in your answer.";
  }
  if (!buttons.every((tag) => /\saria-label=["'][^"']+["']/i.test(tag))) {
    return "Every button needs a descriptive aria-label.";
  }
  if (!images.every((tag) => /\salt=["'][^"']+["']/i.test(tag))) {
    return "Every image needs descriptive alt text.";
  }
  if (!hasFocusStyle(answer)) {
    return "Add a visible keyboard focus style.";
  }
  return null;
};

const checkSubmodules: DrillCheck = (answer) =>
  commandLines(answer).some(
    (line) =>
      line.startsWith("git submodule update ") &&
      line.includes("--init") &&
      line.includes("--recursive"),
  )
    ? null
    : "Update the submodules with both --init and --recursive.";

const checkDiffSummary: DrillCheck = (answer) => {
  if (!/\b(features?|fix(es)?|breaking|changes?)\b/i.test(answer)) {
    return "Group the notes, for example under Features, Fixes or Breaking changes.";
  }
  if ((answer.match(/^\s*[-*]\s+\S/gm) ?? []).length < 2) {
    return "List at least two changes as bullet points.";
  }
  return null;
};

const DRILL_CHECKS: Record<string, DrillCheck> = {
  "merge-conflict-rescue": checkMergeConflict,
  "git-rebase-interactive": checkRebase,
  "git-bisect-debug": checkBisect,
  "git-stash-stack": checkStash,
  "tone-coach-workshop": checkToneCoach,
  "a11y-compliance-audit": checkAccessibility,
  "submodule-dependency-sync": checkSubmodules,
  "pr-diff-ai-summarizer": checkDiffSummary,
};

export function validateDrill(id: string, answer: string): string | null {
  if (!answer.trim()) return "Add your answer before claiming XP.";
  const check = DRILL_CHECKS[id];
  return check ? check(answer) : "This drill cannot be checked yet.";
}
