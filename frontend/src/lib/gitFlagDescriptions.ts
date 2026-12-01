/**
 * Plain-English explanations for common Git flags, shown as tooltips on
 * commands typed into the interactive Git terminal.
 *
 * Several flags mean different things depending on the subcommand (`-d` on
 * `git branch` deletes a branch, `-a` on `git commit` stages tracked files but
 * lists every branch on `git branch`), so flags are keyed per subcommand.
 * `COMMON_GIT_FLAGS` only holds flags that mean the same thing everywhere and
 * is used as a fallback.
 */

type FlagEntry = readonly [flags: readonly string[], description: string];
export type GitFlagTable = Readonly<Record<string, string>>;

const SUBCOMMAND_ENTRIES: Record<string, readonly FlagEntry[]> = {
  add: [
    [
      ["-A", "--all"],
      "Stage every change in the repository: new, modified and deleted files.",
    ],
    [
      ["-u", "--update"],
      "Stage changes to files Git already tracks. New files are left out.",
    ],
    [
      ["-p", "--patch"],
      "Pick which parts (hunks) of each change to stage, one at a time.",
    ],
    [["-f", "--force"], "Stage files even if they are listed in .gitignore."],
    [["-n"], "Dry run: show what would be staged without staging it."],
  ],
  branch: [
    [
      ["-d", "--delete"],
      "Delete the branch. Git refuses if it has commits that are not merged yet.",
    ],
    [["-D"], "Force-delete the branch, even if its commits are not merged."],
    [["-m", "--move"], "Rename a branch."],
    [
      ["-M"],
      "Rename a branch, even if a branch with the new name already exists.",
    ],
    [["-a", "--all"], "List both local and remote-tracking branches."],
    [["-r", "--remotes"], "List only remote-tracking branches."],
    [
      ["-l", "--list"],
      "List branches, optionally only those matching a pattern.",
    ],
    [["-v", "--verbose"], "Show the latest commit on each branch."],
    [
      ["-u", "--set-upstream-to"],
      "Set which remote branch the current branch tracks.",
    ],
  ],
  checkout: [
    [["-b"], "Create a new branch and switch to it right away."],
    [
      ["-B"],
      "Create the branch (or reset it if it already exists) and switch to it.",
    ],
    [
      ["--detach"],
      "Check out a commit directly without being on a branch (detached HEAD).",
    ],
    [
      ["-f", "--force"],
      "Switch even if you have local changes. Those changes are thrown away.",
    ],
  ],
  switch: [
    [["-c", "--create"], "Create a new branch and switch to it right away."],
    [
      ["-C", "--force-create"],
      "Create the branch (or reset it if it already exists) and switch to it.",
    ],
    [
      ["--detach"],
      "Switch to a commit directly without being on a branch (detached HEAD).",
    ],
  ],
  commit: [
    [
      ["-m", "--message"],
      "Use the text that follows as the commit message instead of opening an editor.",
    ],
    [
      ["-a", "--all"],
      "Stage every modified or deleted tracked file before committing. New files are not included.",
    ],
    [
      ["--amend"],
      "Replace the last commit with a new one that also includes your staged changes.",
    ],
    [
      ["--no-edit"],
      "Keep the existing commit message without opening an editor.",
    ],
    [["--allow-empty"], "Create the commit even if it contains no changes."],
    [
      ["-s", "--signoff"],
      "Add a Signed-off-by line with your name and email to the message.",
    ],
    [["-n", "--no-verify"], "Skip the pre-commit and commit-msg hooks."],
  ],
  diff: [
    [
      ["--staged", "--cached"],
      "Compare staged changes with the last commit, i.e. what goes into the next commit.",
    ],
    [
      ["--stat"],
      "Show a summary of changed files and line counts instead of the full diff.",
    ],
    [["--name-only"], "List only the names of the changed files."],
  ],
  log: [
    [
      ["--oneline"],
      "Show each commit on one line: short hash and the first line of the message.",
    ],
    [
      ["--graph"],
      "Draw a text graph of branches and merges next to the commits.",
    ],
    [["--all"], "Show commits from all branches, not just the current one."],
    [
      ["--decorate"],
      "Show branch and tag names next to the commits they point to.",
    ],
    [["-p", "--patch"], "Show the changes (diff) each commit introduced."],
    [["-n"], "Limit how many commits are shown, for example -n 5."],
    [["--stat"], "Show which files each commit changed and by how much."],
    [["--author"], "Only show commits whose author matches the given name."],
  ],
  merge: [
    [
      ["--no-ff"],
      "Always create a merge commit, even when Git could just fast-forward.",
    ],
    [
      ["--ff-only"],
      "Only merge if it is a fast-forward. Otherwise stop without merging.",
    ],
    [
      ["--squash"],
      "Combine the incoming changes into one staged change without creating a merge commit.",
    ],
    [["--abort"], "Stop the merge and go back to how things were before it."],
    [["--continue"], "Finish the merge after you have resolved the conflicts."],
    [["-m"], "Use the text that follows as the merge commit message."],
    [
      ["--no-edit"],
      "Accept the default merge message without opening an editor.",
    ],
  ],
  rebase: [
    [
      ["-i", "--interactive"],
      "Open the list of commits so you can reorder, edit, squash or drop them.",
    ],
    [["--continue"], "Carry on with the rebase after resolving conflicts."],
    [["--abort"], "Cancel the rebase and put the branch back the way it was."],
    [["--skip"], "Skip the commit that is being applied and continue."],
    [["--onto"], "Replay the commits on top of a different base commit."],
  ],
  reset: [
    [
      ["--soft"],
      "Move the branch back to the given commit but keep all changes staged.",
    ],
    [
      ["--mixed"],
      "Move the branch back and unstage the changes, keeping them in your files. This is the default.",
    ],
    [
      ["--hard"],
      "Move the branch back and throw away all staged and unstaged changes. This cannot be undone.",
    ],
  ],
  push: [
    [
      ["-u", "--set-upstream"],
      "Remember this remote branch as the upstream, so later git push and git pull need no arguments.",
    ],
    [
      ["-f", "--force"],
      "Overwrite the remote branch with yours, even if that deletes commits on the remote.",
    ],
    [
      ["--force-with-lease"],
      "Force-push only if the remote branch has not changed since you last fetched it.",
    ],
    [["--tags"], "Also push all of your local tags."],
    [["--all"], "Push all local branches."],
    [["-d", "--delete"], "Delete the named branch or tag on the remote."],
  ],
  pull: [
    [
      ["--rebase"],
      "Replay your local commits on top of the fetched ones instead of creating a merge commit.",
    ],
    [["--no-rebase"], "Merge the fetched changes instead of rebasing."],
    [["--ff-only"], "Only update if it is a fast-forward. Otherwise stop."],
  ],
  fetch: [
    [["--all"], "Fetch from every configured remote."],
    [
      ["-p", "--prune"],
      "Remove remote-tracking branches that were deleted on the remote.",
    ],
    [["--tags"], "Also fetch all tags."],
  ],
  status: [
    [["-s", "--short"], "Show a compact status with one short line per file."],
    [
      ["-b", "--branch"],
      "Show the branch and its tracking info, even in the short format.",
    ],
    [
      ["--porcelain"],
      "Print a stable, machine-readable format meant for scripts.",
    ],
  ],
  stash: [
    [
      ["-u", "--include-untracked"],
      "Also stash untracked files, not just changes to tracked ones.",
    ],
    [
      ["-a", "--all"],
      "Stash everything, including untracked and ignored files.",
    ],
    [
      ["-m", "--message"],
      "Add a description to the stash so it is easier to find later.",
    ],
    [["-p", "--patch"], "Pick which changes to stash, hunk by hunk."],
    [
      ["-k", "--keep-index"],
      "Stash changes but leave whatever is staged in place.",
    ],
  ],
  clone: [
    [
      ["--depth"],
      "Only download the most recent commits (a shallow clone), for example --depth 1.",
    ],
    [
      ["-b", "--branch"],
      "Check out this branch after cloning instead of the default one.",
    ],
    [["--recurse-submodules"], "Also clone and set up any submodules."],
  ],
  init: [
    [
      ["-b", "--initial-branch"],
      "Set the name of the first branch, for example -b main.",
    ],
    [
      ["--bare"],
      "Create a repository without a working directory, usually for a server.",
    ],
  ],
  remote: [
    [["-v", "--verbose"], "Show the fetch and push URL of each remote."],
  ],
  restore: [
    [
      ["-S", "--staged"],
      "Unstage the file. Your edits stay in the working directory.",
    ],
    [
      ["-s", "--source"],
      "Restore the file from a specific commit instead of the staging area.",
    ],
  ],
  rm: [
    [["--cached"], "Stop tracking the file but keep it on disk."],
    [["-r"], "Remove a directory and everything inside it."],
    [
      ["-f", "--force"],
      "Remove the file even if it has changes that are not committed.",
    ],
  ],
  tag: [
    [
      ["-a", "--annotate"],
      "Create an annotated tag that stores who made it, when, and a message.",
    ],
    [["-m", "--message"], "Use the text that follows as the tag message."],
    [["-d", "--delete"], "Delete the tag."],
    [["-l", "--list"], "List tags, optionally only those matching a pattern."],
    [["-v", "--verify"], "Check the GPG signature of the tag."],
  ],
  clean: [
    [
      ["-f", "--force"],
      "Actually delete untracked files. Git asks for this flag as a safety check.",
    ],
    [
      ["-n", "--dry-run"],
      "Show what would be deleted without deleting anything.",
    ],
    [["-d"], "Also remove untracked directories."],
    [["-x"], "Also remove files that .gitignore normally hides."],
  ],
  config: [
    [
      ["--global"],
      "Read or write your user-wide settings instead of only this repository's.",
    ],
    [["--local"], "Read or write settings for this repository only."],
    [["-l", "--list"], "List all config values that apply here."],
    [["--unset"], "Remove a setting."],
  ],
  "cherry-pick": [
    [["-n", "--no-commit"], "Apply the changes but do not commit them yet."],
    [["-x"], "Add a line to the message saying which commit was picked."],
    [["--continue"], "Carry on after resolving conflicts."],
    [["--abort"], "Cancel and go back to how things were before."],
  ],
  revert: [
    [
      ["--no-edit"],
      "Use the default revert message without opening an editor.",
    ],
    [
      ["-n", "--no-commit"],
      "Undo the changes in your files but do not commit yet.",
    ],
    [["--continue"], "Carry on after resolving conflicts."],
    [["--abort"], "Cancel and go back to how things were before."],
  ],
  submodule: [
    [["--init"], "Set up submodules that have not been initialized yet."],
    [["--recursive"], "Also handle submodules nested inside other submodules."],
  ],
};

const COMMON_ENTRIES: readonly FlagEntry[] = [
  [["-h"], "Show a short usage summary for this command."],
  [["--help"], "Open the full manual page for this command."],
  [["-q", "--quiet"], "Quiet: print less output."],
  [["-v", "--verbose"], "Verbose: show more detail in the output."],
  [["--dry-run"], "Show what would happen without actually changing anything."],
  [["--version"], "Print the installed Git version."],
];

// Options written before the subcommand, as in `git -C repo status`. Here `-v`
// prints the Git version instead of meaning "verbose".
const GLOBAL_ENTRIES: readonly FlagEntry[] = [
  [["-v", "--version"], "Print the installed Git version."],
  [["-C"], "Run Git as if it was started in the given directory."],
  [
    ["-c"],
    "Set a config value for this one command only, for example -c user.name=Ada.",
  ],
  [["--git-dir"], "Use the given path as the repository's .git directory."],
  [["--work-tree"], "Use the given path as the working directory."],
];

// Global options that take the next word as their value, so in
// `git -C repo commit` the subcommand is `commit`, not `repo`.
const GLOBAL_OPTIONS_WITH_VALUE: ReadonlySet<string> = new Set([
  "-C",
  "-c",
  "--git-dir",
  "--work-tree",
  "--namespace",
]);

// Short options that take a value. In a group such as `-mfix` the letters
// after one of these are its value (the message "fix"), not more flags.
const SHORT_OPTIONS_WITH_VALUE: Readonly<Record<string, string>> = {
  branch: "u",
  checkout: "bB",
  switch: "cC",
  commit: "m",
  log: "n",
  merge: "m",
  stash: "m",
  clone: "b",
  init: "b",
  restore: "s",
  tag: "m",
};

function buildTable(entries: readonly FlagEntry[]): GitFlagTable {
  const table: Record<string, string> = {};
  for (const [flags, description] of entries) {
    for (const flag of flags) table[flag] = description;
  }
  return Object.freeze(table);
}

/** Flag explanations keyed by subcommand, e.g. `GIT_FLAG_DESCRIPTIONS.reset["--hard"]`. */
export const GIT_FLAG_DESCRIPTIONS: Readonly<Record<string, GitFlagTable>> =
  Object.freeze(
    Object.fromEntries(
      Object.entries(SUBCOMMAND_ENTRIES).map(([subcommand, entries]) => [
        subcommand,
        buildTable(entries),
      ]),
    ),
  );

/** Flags that mean the same thing for every subcommand. */
export const COMMON_GIT_FLAGS: GitFlagTable = buildTable(COMMON_ENTRIES);

/** Options that go before the subcommand, e.g. `git -C <path>`. */
export const GLOBAL_GIT_FLAGS: GitFlagTable = buildTable(GLOBAL_ENTRIES);

const hasOwn = (table: object | undefined, key: string): boolean =>
  table !== undefined && Object.prototype.hasOwnProperty.call(table, key);

function lookupFlag(table: GitFlagTable | undefined, flag: string) {
  if (table && hasOwn(table, flag)) return table[flag];
  if (hasOwn(COMMON_GIT_FLAGS, flag)) return COMMON_GIT_FLAGS[flag];
  return null;
}

/**
 * Explain a single flag for a Git subcommand. Grouped short flags such as
 * `-am` are explained letter by letter when every letter is known, stopping
 * at a letter that takes a value. Without a subcommand the flag is read as a
 * global option. Returns `null` for flags that are not in the dictionary.
 */
export function describeGitFlag(
  subcommand: string | null | undefined,
  flag: string,
): string | null {
  const table = !subcommand
    ? GLOBAL_GIT_FLAGS
    : hasOwn(GIT_FLAG_DESCRIPTIONS, subcommand)
      ? GIT_FLAG_DESCRIPTIONS[subcommand]
      : undefined;
  const withValue =
    subcommand && hasOwn(SHORT_OPTIONS_WITH_VALUE, subcommand)
      ? SHORT_OPTIONS_WITH_VALUE[subcommand]
      : "";

  const direct = lookupFlag(table, flag);
  if (direct) return direct;

  if (/^-[A-Za-z]{2,}$/.test(flag)) {
    const parts: string[] = [];
    for (const letter of flag.slice(1)) {
      const description = lookupFlag(table, `-${letter}`);
      if (!description) return null;
      parts.push(`-${letter}: ${description}`);
      if (withValue.includes(letter)) break;
    }
    return parts.join(" ");
  }

  return null;
}

export interface GitCommandSegment {
  text: string;
  /** Set when `text` is a recognised flag. */
  description?: string;
}

// Whitespace runs, or words made of quoted and unquoted chunks, so a flag-like
// string inside a quoted commit message is never treated as a flag. Like a
// shell, a backslash keeps the next character literal, so `\"` inside double
// quotes does not end them and `\'` outside quotes does not start a quote.
const TOKEN_PATTERN =
  /\s+|(?:"(?:\\[\s\S]|[^"\\])*"?|'[^']*'?|\\[\s\S]?|[^\s"'\\]+)+/g;
const FLAG_PATTERN = /^--?[A-Za-z]/;

/**
 * Split a typed command into plain text and recognised flag segments.
 * Joining every segment's `text` gives back the original command, so the
 * terminal still shows exactly what the user typed.
 */
export function splitGitCommand(command: string): GitCommandSegment[] {
  const segments: GitCommandSegment[] = [];
  const pushText = (text: string) => {
    const last = segments[segments.length - 1];
    if (last && last.description === undefined) last.text += text;
    else segments.push({ text });
  };

  let wordIndex = 0;
  let isGit = false;
  let subcommand: string | null = null;
  let optionsEnded = false;
  let nextIsValue = false;

  for (const token of command.match(TOKEN_PATTERN) ?? []) {
    if (/^\s/.test(token)) {
      pushText(token);
      continue;
    }

    const index = wordIndex++;
    if (index === 0) isGit = token === "git";
    const isValue = nextIsValue;
    nextIsValue = false;

    if (index === 0 || !isGit || optionsEnded || isValue) {
      pushText(token);
      continue;
    }
    if (token === "--") {
      optionsEnded = true;
      pushText(token);
      continue;
    }
    if (!FLAG_PATTERN.test(token)) {
      if (subcommand === null) subcommand = token;
      pushText(token);
      continue;
    }

    const eq = token.startsWith("--") ? token.indexOf("=") : -1;
    const flag = eq === -1 ? token : token.slice(0, eq);
    if (subcommand === null && eq === -1) {
      nextIsValue = GLOBAL_OPTIONS_WITH_VALUE.has(flag);
    }
    const description = describeGitFlag(subcommand, flag);
    if (!description) {
      pushText(token);
      continue;
    }
    segments.push({ text: flag, description });
    if (eq !== -1) pushText(token.slice(eq));
  }

  return segments;
}
