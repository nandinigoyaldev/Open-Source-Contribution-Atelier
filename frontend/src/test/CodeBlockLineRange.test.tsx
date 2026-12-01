import React from "react";
import { render, screen, fireEvent, cleanup } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { MarkdownRenderer } from "../components/ui/MarkdownRenderer";

vi.mock("../components/docs/ArchitectureViewer", () => ({
  ArchitectureViewer: () => <div data-testid="architecture-viewer" />,
}));

function renderCode(lang: string, code: string) {
  return render(
    <MarkdownRenderer
      content={`\`\`\`${lang}\n${code}\n\`\`\``}
      loadGlossaryFn={async () => []}
    />,
  );
}

const lineButton = (line: number) =>
  screen.getByRole("button", { name: `Select line ${line}` });

const copied = () =>
  vi.mocked(navigator.clipboard.writeText).mock.calls.map(([text]) => text);

describe("MarkdownRenderer code block prompts and line ranges (#3579)", () => {
  beforeEach(() => {
    Object.assign(navigator, {
      clipboard: { writeText: vi.fn().mockResolvedValue(undefined) },
    });
  });

  afterEach(() => {
    cleanup();
  });

  it("copies shell commands without prompt markers but keeps redirections", () => {
    renderCode(
      "bash",
      "$ echo hi > out.txt\n$ git log \\\n> --oneline && echo done\n> not a prompt",
    );

    // The prompts stay visible in the lesson, with the characters the author wrote.
    expect(screen.getByText("$ echo hi > out.txt")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Copy code" }));

    expect(copied()).toEqual([
      "echo hi > out.txt\ngit log \\\n--oneline && echo done\n> not a prompt",
    ]);
  });

  it("shows and copies angle brackets and ampersands as written", () => {
    renderCode("js", "if (a < b && b > c) run();\nconst s = 'a&b';");

    expect(screen.getByText("if (a < b && b > c) run();")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Copy code" }));

    expect(copied()).toEqual(["if (a < b && b > c) run();\nconst s = 'a&b';"]);
  });

  it("does not strip a dollar prefix outside shell blocks", () => {
    renderCode("php", "$ total = 1;");

    fireEvent.click(screen.getByRole("button", { name: "Copy code" }));

    expect(copied()).toEqual(["$ total = 1;"]);
  });

  it("numbers every line", () => {
    renderCode("python", "a = 1\n\nb = 2");

    expect(
      screen.getAllByRole("button", { name: /^Select line \d+$/ }),
    ).toHaveLength(3);
    expect(lineButton(2)).toHaveAttribute("aria-pressed", "false");
  });

  it("copies one line after a click and toggles it off on a second click", () => {
    renderCode("python", "a = 1\nb = 2\nc = 3");

    fireEvent.click(lineButton(2));

    expect(lineButton(2)).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("code-block-selection")).toHaveTextContent(
      "Line 2 selected",
    );
    fireEvent.click(screen.getByRole("button", { name: "Copy line 2" }));
    expect(copied()).toEqual(["b = 2"]);

    fireEvent.click(lineButton(2));
    expect(lineButton(2)).toHaveAttribute("aria-pressed", "false");
    expect(
      screen.getByRole("button", { name: "Copy code" }),
    ).toBeInTheDocument();
  });

  it("copies a range after a shift-click, in either direction", () => {
    renderCode("bash", "$ one\n$ two\n$ three\n$ four");

    fireEvent.click(lineButton(3));
    fireEvent.click(lineButton(2), { shiftKey: true });

    expect(lineButton(1)).toHaveAttribute("aria-pressed", "false");
    expect(lineButton(2)).toHaveAttribute("aria-pressed", "true");
    expect(lineButton(3)).toHaveAttribute("aria-pressed", "true");
    expect(lineButton(4)).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(screen.getByRole("button", { name: "Copy lines 2-3" }));
    expect(copied()).toEqual(["two\nthree"]);

    fireEvent.click(lineButton(4), { shiftKey: true });
    expect(
      screen.getByRole("button", { name: "Copy lines 3-4" }),
    ).toBeInTheDocument();
  });

  it("selects a range by dragging over the line numbers", () => {
    renderCode("python", "a = 1\nb = 2\nc = 3");

    fireEvent.mouseDown(lineButton(1), { button: 0 });
    fireEvent.mouseEnter(lineButton(2));
    fireEvent.mouseEnter(lineButton(3));
    fireEvent.mouseUp(lineButton(3));
    fireEvent.click(lineButton(3));

    fireEvent.click(screen.getByRole("button", { name: "Copy lines 1-3" }));
    expect(copied()).toEqual(["a = 1\nb = 2\nc = 3"]);
  });

  it("supports the keyboard: arrows move, shift extends, escape clears", () => {
    renderCode("python", "a = 1\nb = 2\nc = 3");

    // Only one line number is in the tab order.
    expect(lineButton(1)).toHaveAttribute("tabindex", "0");
    expect(lineButton(2)).toHaveAttribute("tabindex", "-1");

    lineButton(1).focus();
    fireEvent.keyDown(lineButton(1), { key: "ArrowDown" });
    expect(lineButton(2)).toHaveFocus();
    expect(lineButton(2)).toHaveAttribute("tabindex", "0");

    fireEvent.keyDown(lineButton(2), { key: "Enter" });
    expect(lineButton(2)).toHaveAttribute("aria-pressed", "true");

    fireEvent.keyDown(lineButton(2), { key: "ArrowDown", shiftKey: true });
    expect(lineButton(3)).toHaveFocus();
    fireEvent.click(screen.getByRole("button", { name: "Copy lines 2-3" }));
    expect(copied()).toEqual(["b = 2\nc = 3"]);

    fireEvent.keyDown(lineButton(3), { key: "Escape" });
    expect(lineButton(3)).toHaveAttribute("aria-pressed", "false");
    expect(screen.queryByRole("button", { name: "Clear" })).toBeNull();
  });

  it("clears the selection with the Clear button", () => {
    renderCode("python", "a = 1\nb = 2");

    fireEvent.click(lineButton(1));
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));

    expect(lineButton(1)).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByTestId("code-block-selection")).toBeEmptyDOMElement();
  });
});
