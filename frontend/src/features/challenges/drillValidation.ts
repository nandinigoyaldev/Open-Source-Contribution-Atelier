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

/** True when the declaration paints something: not none, and not zero width. */
function isVisibleDeclaration(declaration: string): boolean {
  const match = declaration.match(
    /^\s*(outline|box-shadow|border(?:-(?:top|right|bottom|left))?)(-width|-color|-style)?\s*:\s*(.+?)\s*(?:!important)?\s*$/i,
  );
  if (!match) return false;
  const value = match[3].toLowerCase();
  if (/^(none|hidden|transparent|initial|unset)$/.test(value)) return false;
  const lengths = value
    // Colour functions such as rgb(255, 0, 0) contain numbers that are not widths.
    .replace(/\b(rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\([^)]*\)/g, "color")
    .split(/[\s,]+/)
    .filter((token) => /^-?(\d+|\d*\.\d+)([a-z]+)?$/.test(token))
    .map((token) => parseFloat(token));
  if (!lengths.length) return true;
  // A shadow may start with zero offsets; a border or outline may not be 0 wide.
  return match[1].toLowerCase() === "box-shadow"
    ? lengths.some((length) => length !== 0)
    : lengths.every((length) => length !== 0);
}

/**
 * Whether a rule body still paints a focus indicator after the cascade: a later
 * declaration replaces an earlier one unless the earlier one is !important.
 */
function paintsFocus(body: string): boolean {
  const effective = new Map<string, { visible: boolean; important: boolean }>();
  for (const declaration of body.split(";")) {
    const property = declaration.split(":")[0].trim().toLowerCase();
    if (
      !/^(outline|box-shadow|border(-(top|right|bottom|left))?)(-(width|color|style))?$/.test(
        property,
      )
    ) {
      continue;
    }
    const important = /!important/i.test(declaration);
    if (effective.get(property)?.important && !important) continue;
    // A shorthand resets every longhand under it.
    for (const [name, entry] of effective) {
      if (name.startsWith(`${property}-`) && (important || !entry.important)) {
        effective.delete(name);
      }
    }
    effective.set(property, {
      visible: isVisibleDeclaration(declaration),
      important,
    });
  }
  const entries = Array.from(effective);
  return entries.some(
    ([property, { visible }]) =>
      visible &&
      !entries.some(
        ([name, other]) =>
          !other.visible &&
          ["width", "color", "style"].some(
            (part) => name === `${property}-${part}`,
          ),
      ),
  );
}

/** Whether a selector such as `.card button.primary:focus` styles this button. */
function selectsFocused(selector: string, button: string): boolean {
  const subject =
    selector
      .trim()
      .split(/\s*[>+~]\s*|\s+/)
      .pop() ?? "";
  if (!/:focus(-visible)?(?![\w-])/.test(subject)) return false;
  const simple = subject.replace(/::?[\w-]+(\([^)]*\))?|\[[^\]]*\]/g, "");
  const tag = simple.match(/^(\*|[a-z][\w-]*)/i)?.[1].toLowerCase();
  if (tag && tag !== "*" && tag !== "button") return false;
  const attribute = (name: string) =>
    button.match(new RegExp(`\\s${name}=["']([^"']*)["']`, "i"))?.[1] ?? "";
  const classes = `${attribute("class")} ${attribute("className")}`.split(
    /\s+/,
  );
  const ids = simple.match(/#[\w-]+/g) ?? [];
  return (
    (simple.match(/\.[\w-]+/g) ?? []).every((name) =>
      classes.includes(name.slice(1)),
    ) && ids.every((id) => id.slice(1) === attribute("id"))
  );
}

/** A Tailwind focus utility, or a CSS :focus rule that draws on every button. */
function hasFocusStyle(answer: string, buttons: string[]): boolean {
  if (/(?<!:)\bfocus(-visible)?:[a-z]+-/.test(answer)) return true;
  const css = answer.replace(/\/\*[\s\S]*?\*\/|<[^>]*>/g, "\n");
  const visible = Array.from(css.matchAll(/([^{}]+)\{([^{}]*)\}/g)).filter(
    (rule) => paintsFocus(rule[2]),
  );
  return buttons.every((button) =>
    visible.some((rule) =>
      rule[1].split(",").some((selector) => selectsFocused(selector, button)),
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
  if (!hasFocusStyle(answer, buttons)) {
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
