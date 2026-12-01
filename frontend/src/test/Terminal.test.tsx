import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, cleanup, act } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { GitTerminal } from "../components/ui/GitTerminal";
import { GitTerminal as StandaloneGitTerminal } from "../components/GitTerminal";

vi.mock("../hooks/useGitShell", () => {
  const lines = [
    { id: 1, kind: "command", prompt: "~", text: "git checkout -b feature" },
    { id: 2, kind: "output", text: "Switched to a new branch (-b was used)" },
    {
      id: 3,
      kind: "command",
      prompt: "~",
      text: 'git commit -m "--hard docs"',
    },
    { id: 4, kind: "command", prompt: "~", text: "git reset --hard HEAD~1" },
  ];
  const shellState = { editorState: null };
  return {
    useGitShell: () => ({
      lines,
      shellState,
      runCmd: vi.fn(),
      resetShell: vi.fn(),
      navigateHistory: vi.fn(),
      getHistoryEntry: vi.fn().mockReturnValue(""),
      historyIdx: -1,
      saveEditor: vi.fn(),
      closeEditor: vi.fn(),
    }),
  };
});

vi.mock("../hooks/useTerminalAutocomplete", () => {
  const suggestions: never[] = [];
  return {
    useTerminalAutocomplete: () => ({
      suggestions,
      selectedIndex: 0,
      setSelectedIndex: vi.fn(),
      commonCompletionPrefix: "",
    }),
  };
});

afterEach(() => cleanup());

const CHECKOUT_B = "Create a new branch and switch to it right away.";

const getFlag = (flag: string) =>
  screen.getByText(flag, { selector: "[data-git-flag]" });

const tooltipOf = (flag: HTMLElement) => {
  const id = flag.getAttribute("aria-describedby");
  expect(id).toBeTruthy();
  return document.getElementById(id as string) as HTMLElement;
};

describe("Git terminal flag tooltips", () => {
  it("marks flags in typed commands only, not output or quoted text", () => {
    render(<GitTerminal />);
    const flags = Array.from(document.querySelectorAll("[data-git-flag]")).map(
      (el) => el.textContent,
    );
    expect(flags).toEqual(["-b", "-m", "--hard"]);
    expect(
      screen.getByText("Switched to a new branch (-b was used)"),
    ).toBeInTheDocument();
  });

  it("links each flag to a hidden tooltip with its explanation", () => {
    render(<GitTerminal />);
    const flag = getFlag("-b");
    const tooltip = tooltipOf(flag);

    expect(tooltip).toHaveAttribute("role", "tooltip");
    expect(tooltip).toHaveTextContent(CHECKOUT_B);
    expect(tooltip).not.toBeVisible();
    expect(flag).toHaveAttribute("tabindex", "0");
    expect(flag).toHaveAccessibleDescription(CHECKOUT_B);
  });

  it("shows on hover, hides on pointer leave and on Escape", async () => {
    const user = userEvent.setup();
    render(<GitTerminal />);
    const flag = getFlag("--hard");
    const tooltip = tooltipOf(flag);

    await user.hover(flag);
    expect(tooltip).toBeVisible();
    expect(tooltip).toHaveTextContent(/cannot be undone/);

    await user.unhover(flag);
    expect(tooltip).not.toBeVisible();

    await user.hover(flag);
    expect(tooltip).toBeVisible();
    await user.keyboard("{Escape}");
    expect(tooltip).not.toBeVisible();
  });

  it("shows on keyboard focus, keeps focus on the flag and closes with Escape", async () => {
    const user = userEvent.setup();
    render(<GitTerminal />);
    const flag = getFlag("-b");
    const tooltip = tooltipOf(flag);

    act(() => flag.focus());
    expect(flag).toHaveFocus();
    expect(tooltip).toBeVisible();

    await user.keyboard("{Escape}");
    expect(tooltip).not.toBeVisible();
    expect(flag).toHaveFocus();
  });

  it("lets Shift+Tab reach the flags from the input while Tab stays put", async () => {
    const user = userEvent.setup();
    render(<GitTerminal />);
    const input = screen.getByLabelText("Git terminal input");
    act(() => input.focus());

    await user.tab();
    expect(input).toHaveFocus();

    await user.tab({ shift: true });
    const flag = getFlag("--hard");
    expect(flag).toHaveFocus();
    expect(tooltipOf(flag)).toBeVisible();
  });

  it("opens on tap without sending focus to the input", async () => {
    const user = userEvent.setup();
    render(<GitTerminal />);
    const flag = getFlag("-m");

    await user.click(flag);
    expect(tooltipOf(flag)).toBeVisible();
    expect(screen.getByLabelText("Git terminal input")).not.toHaveFocus();
  });

  it("adds tooltips to echoed commands in the standalone terminal", async () => {
    const user = userEvent.setup();
    render(<StandaloneGitTerminal />);

    await user.type(
      screen.getByPlaceholderText("Type a command..."),
      'git commit -m "first"{Enter}',
    );

    const flag = getFlag("-m");
    expect(tooltipOf(flag)).toHaveTextContent(
      "Use the text that follows as the commit message instead of opening an editor.",
    );
    // The echoed line still reads exactly as typed once the hidden tooltip
    // text is left out.
    const line = flag.closest(".terminal-line")?.cloneNode(true) as HTMLElement;
    line.querySelectorAll('[role="tooltip"]').forEach((t) => t.remove());
    expect(line.textContent).toBe('$ git commit -m "first"');
  });
});
