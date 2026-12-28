import { describe, expect, it } from "vitest";
import { resolveTriageShortcut } from "../lib/issueTriageShortcuts";

describe("issueTriageShortcuts", () => {
  const makeEvent = (
    key: string,
    overrides: Partial<Pick<KeyboardEvent, "ctrlKey" | "metaKey" | "altKey" | "target">> = {},
  ) => ({
    key,
    ctrlKey: false,
    metaKey: false,
    altKey: false,
    target: null,
    ...overrides,
  });

  it("maps triage shortcut keys to their actions", () => {
    expect(resolveTriageShortcut(makeEvent("l"))).toBe("label");
    expect(resolveTriageShortcut(makeEvent("s"))).toBe("severity");
    expect(resolveTriageShortcut(makeEvent("n"))).toBe("skip");
    expect(resolveTriageShortcut(makeEvent("o"))).toBe("open-issue");
    expect(resolveTriageShortcut(makeEvent("?"))).toBe("help");
    expect(resolveTriageShortcut(makeEvent("Escape"))).toBe("close-help");
  });

  it("suppresses shortcuts inside inputs, textareas, and contentEditable elements", () => {
    expect(
      resolveTriageShortcut(
        makeEvent("l", { target: { tagName: "INPUT" } as unknown as EventTarget }),
      ),
    ).toBeNull();
    expect(
      resolveTriageShortcut(
        makeEvent("s", { target: { tagName: "TEXTAREA" } as unknown as EventTarget }),
      ),
    ).toBeNull();
    expect(
      resolveTriageShortcut(
        makeEvent("n", {
          target: { tagName: "DIV", isContentEditable: true } as unknown as EventTarget,
        }),
      ),
    ).toBeNull();
  });

  it("ignores shortcuts when modifier keys are held", () => {
    expect(resolveTriageShortcut(makeEvent("l", { ctrlKey: true }))).toBeNull();
    expect(resolveTriageShortcut(makeEvent("s", { metaKey: true }))).toBeNull();
    expect(resolveTriageShortcut(makeEvent("n", { altKey: true }))).toBeNull();
  });
});
