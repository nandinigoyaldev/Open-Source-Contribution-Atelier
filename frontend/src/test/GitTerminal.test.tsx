import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { GitTerminal } from "../components/ui/GitTerminal";

function renderTerminal() {
  return render(
    <MemoryRouter>
      <GitTerminal />
    </MemoryRouter>,
  );
}

function typeIntoTerminal(text: string) {
  const input = screen.getByLabelText(
    "Git terminal input",
  ) as HTMLInputElement;
  fireEvent.change(input, { target: { value: text } });
  return input;
}

function openResetModal() {
  fireEvent.click(screen.getByRole("button", { name: /reset terminal/i }));
  return screen.getByRole("alertdialog");
}

describe("GitTerminal reset confirmation", () => {
  beforeEach(() => {
    // jsdom does not implement scrollIntoView
    Element.prototype.scrollIntoView = vi.fn();
  });

  afterEach(cleanup);

  it("asks for confirmation instead of resetting immediately", () => {
    renderTerminal();
    const input = typeIntoTerminal("git status");

    const dialog = openResetModal();

    expect(dialog).toHaveTextContent("All uncommitted work will be lost.");
    expect(input.value).toBe("git status");
  });

  it("does not reset when the user cancels", () => {
    renderTerminal();
    const input = typeIntoTerminal("git status");

    openResetModal();
    fireEvent.click(screen.getByRole("button", { name: /^cancel$/i }));

    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(input.value).toBe("git status");
  });

  it("cancels on Escape without resetting", () => {
    renderTerminal();
    const input = typeIntoTerminal("git status");

    openResetModal();
    fireEvent.keyDown(document, { key: "Escape" });

    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(input.value).toBe("git status");
  });

  it("focuses Cancel when the modal opens", () => {
    renderTerminal();
    openResetModal();

    expect(screen.getByRole("button", { name: /^cancel$/i })).toHaveFocus();
  });

  it("resets when the user confirms", () => {
    renderTerminal();
    const input = typeIntoTerminal("git status");

    const dialog = openResetModal();
    fireEvent.click(
      within(dialog).getByRole("button", { name: /reset exercise/i }),
    );

    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(input.value).toBe("");
  });

  it("returns focus to the terminal input when cancelled", () => {
    renderTerminal();
    const input = typeIntoTerminal("git status");

    openResetModal();
    fireEvent.click(screen.getByRole("button", { name: /^cancel$/i }));

    expect(input).toHaveFocus();
  });

  it("keeps Tab focus inside the dialog", () => {
    renderTerminal();
    const dialog = openResetModal();
    const cancel = within(dialog).getByRole("button", { name: /^cancel$/i });
    const confirm = within(dialog).getByRole("button", {
      name: /reset exercise/i,
    });

    fireEvent.keyDown(cancel, { key: "Tab", shiftKey: true });
    expect(confirm).toHaveFocus();

    fireEvent.keyDown(confirm, { key: "Tab" });
    expect(cancel).toHaveFocus();
  });
});
