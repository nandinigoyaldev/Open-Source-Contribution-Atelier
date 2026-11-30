import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  copyText,
  getCopyableCode,
  isShellLanguage,
  stripShellPrompts,
} from "./clipboard";

function mockExecCommand(result: boolean) {
  const mock = vi.fn().mockReturnValue(result);
  Object.defineProperty(document, "execCommand", {
    configurable: true,
    writable: true,
    value: mock,
  });
  return mock;
}

describe("copyText", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    Reflect.deleteProperty(document, "execCommand");
  });

  it("uses the Clipboard API when available", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText },
    });

    await expect(copyText("git status")).resolves.toEqual({
      ok: true,
      method: "clipboard-api",
    });
    expect(writeText).toHaveBeenCalledWith("git status");
  });

  it("falls back when Clipboard API is unavailable", async () => {
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: undefined,
    });
    const execCommand = mockExecCommand(true);

    await expect(copyText("line one\nline two")).resolves.toEqual({
      ok: true,
      method: "exec-command",
    });
    expect(execCommand).toHaveBeenCalledWith("copy");
    expect(document.querySelector('textarea[aria-hidden="true"]')).toBeNull();
  });

  it("falls back after Clipboard API permission failure", async () => {
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: {
        writeText: vi
          .fn()
          .mockRejectedValue(new DOMException("Denied", "NotAllowedError")),
      },
    });
    mockExecCommand(true);

    await expect(copyText("safe value")).resolves.toEqual({
      ok: true,
      method: "exec-command",
    });
  });

  it("returns a typed failure when both methods fail", async () => {
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: {
        writeText: vi
          .fn()
          .mockRejectedValue(new DOMException("Denied", "NotAllowedError")),
      },
    });
    mockExecCommand(false);

    const result = await copyText("safe value");
    expect(result.ok).toBe(false);

    if (!result.ok) {
      expect(result.error.code).toBe("PERMISSION_DENIED");
    }
  });

  it("rejects empty text", async () => {
    const result = await copyText("");
    expect(result.ok).toBe(false);

    if (!result.ok) {
      expect(result.error.code).toBe("EMPTY_TEXT");
    }
  });
});

describe("isShellLanguage", () => {
  it("accepts shell fence languages in any case", () => {
    for (const language of [
      "bash",
      "sh",
      "shell",
      "console",
      "ZSH",
      " Bash ",
    ]) {
      expect(isShellLanguage(language)).toBe(true);
    }
  });

  it("rejects other languages and missing values", () => {
    for (const language of ["python", "powershell", "", null, undefined]) {
      expect(isShellLanguage(language)).toBe(false);
    }
  });
});

describe("stripShellPrompts", () => {
  it("removes a leading dollar prompt from every command", () => {
    expect(stripShellPrompts("$ git status\n$ git add .")).toBe(
      "git status\ngit add .",
    );
  });

  it("leaves text without prompts untouched", () => {
    const script = "git status\necho $HOME\nprice=$ 5";
    expect(stripShellPrompts(script)).toBe(script);
  });

  it("keeps dollar signs that are not prompts", () => {
    expect(stripShellPrompts("$ echo $HOME $ 1\n$5\n$")).toBe(
      "echo $HOME $ 1\n$5\n$",
    );
  });

  it("keeps indentation and the number of lines", () => {
    const input = "  $ npm ci\n\n  $ npm test\n";
    const output = stripShellPrompts(input);
    expect(output).toBe("  npm ci\n\n  npm test\n");
    expect(output.split("\n")).toHaveLength(input.split("\n").length);
  });

  it("removes continuation prompts of a multi-line command", () => {
    expect(
      stripShellPrompts(
        "$ docker run \\\n>   --rm \\\n>   alpine\n$ git log |\n> head",
      ),
    ).toBe("docker run \\\n  --rm \\\n  alpine\ngit log |\nhead");
  });

  it("removes continuation prompts inside an open quote", () => {
    expect(
      stripShellPrompts("$ git commit -m 'first line\n> second line'\n$ ls"),
    ).toBe("git commit -m 'first line\nsecond line'\nls");
  });

  it("keeps redirections", () => {
    expect(
      stripShellPrompts("$ echo hi > out.txt\n$ cat < in.txt >> log"),
    ).toBe("echo hi > out.txt\ncat < in.txt >> log");
    expect(stripShellPrompts("> out.txt")).toBe("> out.txt");
    expect(stripShellPrompts("> /tmp/a.log\n> b.log")).toBe(
      "> /tmp/a.log\n> b.log",
    );
  });

  it("keeps output lines that start with an angle bracket", () => {
    const transcript = "$ git diff --stat\n> not a prompt\n$ ls";
    expect(stripShellPrompts(transcript)).toBe(
      "git diff --stat\n> not a prompt\nls",
    );
  });

  it("does not touch a heredoc body", () => {
    const script = "cat <<EOF > notes.md\n> quoted line\n$ not a prompt\nEOF";
    expect(stripShellPrompts(script)).toBe(script);
    expect(stripShellPrompts(`$ ${script}\n$ ls`)).toBe(`${script}\nls`);
  });

  it("removes continuation prompts from a heredoc typed at a prompt", () => {
    expect(
      stripShellPrompts("$ cat <<'EOF' > a.txt\n> one\n> > two\n> EOF\n$ ls"),
    ).toBe("cat <<'EOF' > a.txt\none\n> two\nEOF\nls");
  });

  it("does not treat a here-string as a heredoc", () => {
    expect(stripShellPrompts("$ grep a <<< abc\n$ ls")).toBe(
      "grep a <<< abc\nls",
    );
  });

  it("removes angle prompts when every line has one", () => {
    expect(stripShellPrompts("> npm install\n> npm test")).toBe(
      "npm install\nnpm test",
    );
    expect(stripShellPrompts("> ls")).toBe("ls");
  });

  it("keeps angle brackets when only some lines have one", () => {
    const script = "echo start \\\n> out.txt\necho done";
    expect(stripShellPrompts(script)).toBe(script);
  });
});

describe("getCopyableCode", () => {
  const transcript = "$ git add .\n$ git commit \\\n>   -m msg\n$ git push";

  it("strips prompts only for shell languages", () => {
    expect(getCopyableCode(transcript, { language: "bash" })).toBe(
      "git add .\ngit commit \\\n  -m msg\ngit push",
    );
    expect(getCopyableCode("$ x = 1", { language: "php" })).toBe("$ x = 1");
    expect(getCopyableCode("$ x = 1")).toBe("$ x = 1");
  });

  it("returns only the selected lines", () => {
    expect(
      getCopyableCode(transcript, {
        language: "console",
        range: { start: 2, end: 3 },
      }),
    ).toBe("git commit \\\n  -m msg");
    expect(getCopyableCode("a\nb\nc", { range: { start: 2, end: 2 } })).toBe(
      "b",
    );
  });

  it("accepts a reversed or out of bounds range", () => {
    expect(getCopyableCode("a\nb\nc", { range: { start: 3, end: 2 } })).toBe(
      "b\nc",
    );
    expect(getCopyableCode("a\nb\nc", { range: { start: 0, end: 9 } })).toBe(
      "a\nb\nc",
    );
  });
});
