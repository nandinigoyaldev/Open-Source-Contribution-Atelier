export type ClipboardMethod = "clipboard-api" | "exec-command";

export type ClipboardResult =
  | { ok: true; method: ClipboardMethod }
  | {
      ok: false;
      method: ClipboardMethod | "unavailable";
      error: ClipboardError;
    };

export type ClipboardErrorCode =
  | "EMPTY_TEXT"
  | "DOCUMENT_UNAVAILABLE"
  | "PERMISSION_DENIED"
  | "COPY_FAILED";

export class ClipboardError extends Error {
  readonly code: ClipboardErrorCode;

  constructor(code: ClipboardErrorCode, message: string) {
    super(message);
    this.name = "ClipboardError";
    this.code = code;
  }
}

function normalizeClipboardError(error: unknown): ClipboardError {
  if (
    error instanceof DOMException &&
    (error.name === "NotAllowedError" || error.name === "SecurityError")
  ) {
    return new ClipboardError(
      "PERMISSION_DENIED",
      "Clipboard permission was denied.",
    );
  }

  return new ClipboardError("COPY_FAILED", "The text could not be copied.");
}

function copyWithExecCommand(text: string): ClipboardResult {
  if (
    typeof document === "undefined" ||
    !document.body ||
    typeof document.execCommand !== "function"
  ) {
    return {
      ok: false,
      method: "unavailable",
      error: new ClipboardError(
        "DOCUMENT_UNAVAILABLE",
        "Clipboard copying is unavailable in this environment.",
      ),
    };
  }

  const activeElement =
    document.activeElement instanceof HTMLElement
      ? document.activeElement
      : null;
  const selection = window.getSelection?.() ?? null;
  const savedRanges: Range[] = [];

  if (selection) {
    for (let index = 0; index < selection.rangeCount; index += 1) {
      savedRanges.push(selection.getRangeAt(index).cloneRange());
    }
  }

  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.setAttribute("readonly", "");
  textarea.setAttribute("aria-hidden", "true");
  textarea.tabIndex = -1;
  textarea.style.position = "fixed";
  textarea.style.insetInlineStart = "-9999px";
  textarea.style.top = "0";
  textarea.style.opacity = "0";
  textarea.style.pointerEvents = "none";

  document.body.appendChild(textarea);

  try {
    textarea.focus();
    textarea.select();
    textarea.setSelectionRange(0, textarea.value.length);

    if (!document.execCommand("copy")) {
      return {
        ok: false,
        method: "exec-command",
        error: new ClipboardError(
          "COPY_FAILED",
          "The browser rejected the copy request.",
        ),
      };
    }

    return { ok: true, method: "exec-command" };
  } catch {
    return {
      ok: false,
      method: "exec-command",
      error: new ClipboardError(
        "COPY_FAILED",
        "The browser could not complete the copy request.",
      ),
    };
  } finally {
    textarea.remove();

    if (selection) {
      selection.removeAllRanges();
      savedRanges.forEach((range) => selection.addRange(range));
    }

    activeElement?.focus();
  }
}

/** Copies text without logging or exposing the copied value. */
export async function copyText(text: string): Promise<ClipboardResult> {
  if (text.length === 0) {
    return {
      ok: false,
      method: "unavailable",
      error: new ClipboardError("EMPTY_TEXT", "There is no text to copy."),
    };
  }

  if (
    typeof navigator !== "undefined" &&
    navigator.clipboard &&
    typeof navigator.clipboard.writeText === "function"
  ) {
    try {
      await navigator.clipboard.writeText(text);
      return { ok: true, method: "clipboard-api" };
    } catch (error) {
      const fallbackResult = copyWithExecCommand(text);

      if (fallbackResult.ok) {
        return fallbackResult;
      }

      return {
        ok: false,
        method: fallbackResult.method,
        error: normalizeClipboardError(error),
      };
    }
  }

  return copyWithExecCommand(text);
}

const SHELL_LANGUAGES = new Set([
  "bash",
  "sh",
  "shell",
  "zsh",
  "console",
  "terminal",
  "shell-session",
  "shellsession",
]);

/** True for code fence languages whose content is typed into a terminal. */
export function isShellLanguage(language: string | null | undefined): boolean {
  return SHELL_LANGUAGES.has((language ?? "").trim().toLowerCase());
}

const DOLLAR_PROMPT = /^(\s*)\$ +(?=\S)/;
const ANGLE_PROMPT = /^(\s*)> ?/;
const HEREDOC_START = /(?:^|[^<])<<-?\s*(["']?)([A-Za-z_][A-Za-z0-9_]*)\1/;

/**
 * Tells whether a command is still waiting for more input, which is when a
 * terminal shows the `> ` continuation prompt on the next line.
 */
function isCommandOpen(command: string): boolean {
  let quote: "'" | '"' | null = null;
  let stripped = "";

  for (let index = 0; index < command.length; index += 1) {
    const char = command[index];

    if (quote === "'") {
      if (char === "'") quote = null;
      continue;
    }
    if (char === "\\" && index + 1 < command.length) {
      index += 1;
      continue;
    }
    if (quote === '"') {
      if (char === '"') quote = null;
      continue;
    }
    if (char === "'" || char === '"') {
      quote = char;
      continue;
    }
    if (char === "#" && (index === 0 || /\s/.test(command[index - 1]))) {
      break;
    }
    stripped += char;
  }

  if (quote !== null) return true;
  return /(\\|\||&&)\s*$/.test(stripped);
}

function looksLikePath(token: string): boolean {
  return token.includes("/") || token.includes(".");
}

/**
 * Removes terminal prompt markers from a shell snippet so it can be pasted
 * straight into a terminal.
 *
 * - A leading `$ ` is removed from every command line.
 * - A leading `> ` is removed only where it is a prompt: on the continuation
 *   lines of a `$ ` command (after a trailing backslash, pipe, `&&`, open quote
 *   or inside its heredoc), or when every line of the snippet starts with it.
 * - Redirections (`echo hi > out.txt`, a lone `> out.txt`), heredoc bodies and
 *   output lines keep their `>`.
 *
 * The number of lines never changes, so line numbers stay valid afterwards.
 */
export function stripShellPrompts(text: string): string {
  const lines = text.split("\n");

  if (!lines.some((line) => DOLLAR_PROMPT.test(line))) {
    const filled = lines.filter((line) => line.trim().length > 0);
    const rests = filled.map((line) =>
      /^\s*> +\S/.test(line) ? line.replace(/^\s*> +/, "").trim() : null,
    );
    const allPrompted =
      rests.length > 0 && rests.every((rest) => rest !== null);
    const hasCommand = rests.some(
      (rest) => rest !== null && (/\s/.test(rest) || !looksLikePath(rest)),
    );
    if (!allPrompted || !hasCommand) return text;
    return lines.map((line) => line.replace(/^(\s*)> +/, "$1")).join("\n");
  }

  const result = [...lines];
  let command: string | null = null;
  let index = 0;

  const openHeredoc = (source: string, prompted: boolean): boolean => {
    const match = source.match(HEREDOC_START);
    if (!match) return false;

    const delimiter = match[2];
    const bodyStart = index + 1;
    let end = bodyStart;
    while (
      end < lines.length &&
      lines[end].trim() !== delimiter &&
      lines[end].replace(ANGLE_PROMPT, "").trim() !== delimiter
    ) {
      end += 1;
    }
    const last = Math.min(end, lines.length - 1);
    const body = lines.slice(bodyStart, last + 1);

    if (
      prompted &&
      body.length > 0 &&
      body.every((l) => /^\s*>( |$)/.test(l))
    ) {
      for (let line = bodyStart; line <= last; line += 1) {
        result[line] = lines[line].replace(ANGLE_PROMPT, "$1");
      }
    }
    index = last + 1;
    return true;
  };

  while (index < lines.length) {
    const line = lines[index];

    if (command !== null && /^\s*> /.test(line)) {
      const rest = line.replace(/^(\s*)> /, "$1");
      result[index] = rest;
      command = `${command}\n${rest}`;
    } else if (DOLLAR_PROMPT.test(line)) {
      const rest = line.replace(DOLLAR_PROMPT, "$1");
      result[index] = rest;
      command = rest;
    } else if (command !== null) {
      command = `${command}\n${line}`;
    } else {
      if (!openHeredoc(line, false)) index += 1;
      continue;
    }

    const prompted = command;
    const lastLine = prompted.slice(prompted.lastIndexOf("\n") + 1);
    if (openHeredoc(lastLine, true)) {
      command = null;
      continue;
    }
    if (!isCommandOpen(prompted)) command = null;
    index += 1;
  }

  return result.join("\n");
}

/** A 1-based, inclusive range of lines in a code snippet. */
export interface LineRange {
  start: number;
  end: number;
}

export interface CopyableCodeOptions {
  language?: string | null;
  range?: LineRange | null;
}

/**
 * Returns what the copy button of a code snippet should put on the clipboard:
 * the selected lines (or everything), without prompt markers for shell code.
 */
export function getCopyableCode(
  code: string,
  { language, range }: CopyableCodeOptions = {},
): string {
  const cleaned = isShellLanguage(language) ? stripShellPrompts(code) : code;
  if (!range) return cleaned;

  const lines = cleaned.split("\n");
  const start = Math.max(1, Math.min(range.start, range.end));
  const end = Math.min(lines.length, Math.max(range.start, range.end));
  return lines.slice(start - 1, end).join("\n");
}
