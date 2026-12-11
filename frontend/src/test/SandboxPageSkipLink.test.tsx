import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { SandboxPage } from "../pages/SandboxPage";

// Stand in for the workspace: only the editor region matters here, with the
// same id, tabindex and label the real ProjectWorkspace renders.
vi.mock("../components/ui/ProjectWorkspace", () => ({
  ProjectWorkspace: () => (
    <div>
      <button type="button">Explorer action</button>
      <div
        id="tour-sandbox-editor"
        tabIndex={-1}
        role="region"
        aria-label="Code editor"
      />
    </div>
  ),
}));

vi.mock("../components/ui/OnboardingTour", () => ({
  OnboardingTour: () => null,
}));

vi.mock("../components/ui/TerminalReplay", () => ({
  TerminalReplay: () => null,
}));

vi.mock("../hooks/useTerminalReplayFromHash", () => ({
  useTerminalReplayFromHash: () => ({
    commands: [],
    sessionName: "",
    hasReplayHash: false,
    error: null,
    reloadFromHash: vi.fn(),
  }),
}));

vi.mock("../hooks/useSandboxCore", () => ({
  isSandboxSoundEnabled: () => true,
  setSandboxSoundEnabled: vi.fn(),
}));

afterEach(cleanup);

describe("sandbox skip link", () => {
  it("renders a visually hidden skip link to the code editor", () => {
    render(<SandboxPage />);
    const skipLink = screen.getByRole("link", {
      name: /skip to code editor/i,
    });
    expect(skipLink).toHaveAttribute("href", "#tour-sandbox-editor");
    expect(skipLink).toHaveClass("sr-only");
    expect(skipLink).toHaveClass("focus:not-sr-only");
  });

  it("is the first focusable element on the page", () => {
    render(<SandboxPage />);
    const skipLink = screen.getByRole("link", {
      name: /skip to code editor/i,
    });
    expect(
      document.querySelector("a, button, input, select, textarea"),
    ).toBe(skipLink);
    skipLink.focus();
    expect(document.activeElement).toBe(skipLink);
  });

  it("moves focus to the editor region when activated", () => {
    render(<SandboxPage />);
    const skipLink = screen.getByRole("link", {
      name: /skip to code editor/i,
    });
    const editorRegion = screen.getByRole("region", {
      name: /code editor/i,
    });
    fireEvent.click(skipLink);
    expect(document.activeElement).toBe(editorRegion);
  });
});
