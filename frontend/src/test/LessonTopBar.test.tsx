import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it } from "vitest";
import { LessonTopBar } from "../components/LessonTopBar";

function renderBar(props: Partial<React.ComponentProps<typeof LessonTopBar>>) {
  return render(
    <MemoryRouter>
      <LessonTopBar
        points={40}
        isSidebarOpen={false}
        isZenMode={false}
        onToggleSidebar={() => {}}
        {...props}
      />
    </MemoryRouter>,
  );
}

describe("LessonTopBar mobile layout", () => {
  afterEach(cleanup);

  it("labels the navigation actions", () => {
    renderBar({});
    expect(
      screen.getByRole("link", { name: "Back to Dashboard" }),
    ).toHaveAttribute("href", "/dashboard");
    expect(
      screen.getByRole("button", { name: "Open lesson outline" }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("XP Bounties: 40")).toBeInTheDocument();
    expect(screen.getByRole("banner")).not.toHaveAttribute("inert");
  });

  it("switches the outline label when the sidebar is open", () => {
    renderBar({ isSidebarOpen: true });
    expect(
      screen.getByRole("button", { name: "Close lesson outline" }),
    ).toBeInTheDocument();
  });

  it("lets the header shrink instead of overflowing on narrow screens", () => {
    renderBar({});
    const header = screen.getByRole("banner");
    expect(header).toHaveClass("gap-2", "px-3", "sm:px-6");
    const back = screen.getByRole("link", { name: "Back to Dashboard" });
    expect(back.parentElement).toHaveClass("min-w-0");
    expect(screen.getByLabelText("XP Bounties: 40")).toHaveClass(
      "whitespace-nowrap",
    );
    expect(screen.getByText("Exit")).toHaveClass("sm:hidden");
  });

  it("shows the word count and reading time once the lesson has text", () => {
    renderBar({ wordCount: 453 });
    expect(screen.getByText("~450 words ·")).toHaveClass("hidden", "sm:inline");
    expect(screen.getByText("3 min read", { exact: false })).toHaveClass(
      "whitespace-nowrap",
    );
  });

  it("adds five minutes per coding challenge to the estimate", () => {
    renderBar({ wordCount: 453, challengeCount: 2 });
    expect(
      screen.getByText("13 min: 3 min read + 2 challenges", { exact: false }),
    ).toBeInTheDocument();
  });

  it("shows no reading badge while the lesson is empty", () => {
    renderBar({});
    expect(screen.queryByText(/min read/)).not.toBeInTheDocument();
  });

  it("hides the header and disables its controls in Zen Mode", () => {
    renderBar({ isZenMode: true });
    expect(screen.getByRole("banner")).toHaveClass("-translate-y-full", "h-0");
    expect(screen.getByRole("banner")).toHaveAttribute("inert");
  });
});
