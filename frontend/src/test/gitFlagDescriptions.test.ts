import { describe, it, expect } from "vitest";
import {
  COMMON_GIT_FLAGS,
  GIT_FLAG_DESCRIPTIONS,
  describeGitFlag,
  splitGitCommand,
} from "../lib/gitFlagDescriptions";

const flagsOf = (command: string) =>
  splitGitCommand(command)
    .filter((s) => s.description)
    .map((s) => s.text);

describe("gitFlagDescriptions dictionary", () => {
  it("covers the flags named in the issue", () => {
    expect(GIT_FLAG_DESCRIPTIONS.checkout["-b"]).toBe(
      "Create a new branch and switch to it right away.",
    );
    expect(GIT_FLAG_DESCRIPTIONS.reset["--hard"]).toMatch(
      /throw away all staged and unstaged changes/,
    );
  });

  it("only has non-empty descriptions keyed by real flag names", () => {
    const tables = [...Object.values(GIT_FLAG_DESCRIPTIONS), COMMON_GIT_FLAGS];
    for (const table of tables) {
      for (const [flag, description] of Object.entries(table)) {
        expect(flag).toMatch(/^(-[A-Za-z]|--[a-z][a-z-]*)$/);
        expect(description.trim().length).toBeGreaterThan(10);
      }
    }
  });

  it("is frozen so callers cannot change it", () => {
    expect(Object.isFrozen(GIT_FLAG_DESCRIPTIONS)).toBe(true);
    expect(Object.isFrozen(GIT_FLAG_DESCRIPTIONS.commit)).toBe(true);
  });
});

describe("describeGitFlag", () => {
  it("uses the meaning for the given subcommand", () => {
    expect(describeGitFlag("commit", "-a")).toMatch(/^Stage every modified/);
    expect(describeGitFlag("branch", "-a")).toBe(
      "List both local and remote-tracking branches.",
    );
    expect(describeGitFlag("branch", "-d")).toMatch(/not merged yet/);
    expect(describeGitFlag("branch", "-D")).toMatch(/^Force-delete/);
  });

  it("treats long and short aliases the same", () => {
    expect(describeGitFlag("push", "--set-upstream")).toBe(
      describeGitFlag("push", "-u"),
    );
    expect(describeGitFlag("diff", "--cached")).toBe(
      describeGitFlag("diff", "--staged"),
    );
  });

  it("falls back to flags that mean the same everywhere", () => {
    expect(describeGitFlag("show", "--help")).toBe(COMMON_GIT_FLAGS["--help"]);
    expect(describeGitFlag(null, "--version")).toBe(
      "Print the installed Git version.",
    );
  });

  it("explains grouped short flags letter by letter", () => {
    expect(describeGitFlag("commit", "-am")).toBe(
      `-a: ${GIT_FLAG_DESCRIPTIONS.commit["-a"]} -m: ${GIT_FLAG_DESCRIPTIONS.commit["-m"]}`,
    );
    expect(describeGitFlag("commit", "-az")).toBeNull();
  });

  it("returns null for unknown flags and odd subcommand names", () => {
    expect(describeGitFlag("checkout", "--made-up")).toBeNull();
    expect(describeGitFlag("log", "-b")).toBeNull();
    expect(describeGitFlag("constructor", "-b")).toBeNull();
    expect(describeGitFlag("commit", "toString")).toBeNull();
  });
});

describe("splitGitCommand", () => {
  it("keeps the original text when the segments are joined", () => {
    const command = 'git   commit -am "fix: tidy --hard reset docs"';
    expect(
      splitGitCommand(command)
        .map((s) => s.text)
        .join(""),
    ).toBe(command);
  });

  it("marks recognised flags with their description", () => {
    expect(splitGitCommand("git checkout -b feature")).toEqual([
      { text: "git checkout " },
      {
        text: "-b",
        description: "Create a new branch and switch to it right away.",
      },
      { text: " feature" },
    ]);
    expect(flagsOf("git log --oneline --graph --all")).toEqual([
      "--oneline",
      "--graph",
      "--all",
    ]);
  });

  it("ignores flag-like text inside quoted messages", () => {
    expect(flagsOf('git commit -m "use -b and --hard"')).toEqual(["-m"]);
    expect(flagsOf("git commit -m 'reset --hard'")).toEqual(["-m"]);
  });

  it("splits --flag=value and only marks the flag part", () => {
    expect(splitGitCommand('git commit --message="first commit"')).toEqual([
      { text: "git commit " },
      {
        text: "--message",
        description: GIT_FLAG_DESCRIPTIONS.commit["--message"],
      },
      { text: '="first commit"' },
    ]);
  });

  it("leaves unknown flags, paths after -- and non-git commands alone", () => {
    expect(flagsOf("git checkout --made-up main")).toEqual([]);
    expect(flagsOf("git checkout -- -b")).toEqual([]);
    expect(flagsOf("ls -la")).toEqual([]);
    expect(flagsOf("echo git -b")).toEqual([]);
    expect(splitGitCommand("")).toEqual([]);
  });
});
