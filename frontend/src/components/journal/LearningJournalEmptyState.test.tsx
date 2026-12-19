import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { LearningJournalEmptyState } from "./LearningJournalEmptyState";

describe("LearningJournalEmptyState", () => {
  it("shows an illustration, a helpful prompt and a first-entry action", () => {
    render(<LearningJournalEmptyState />);

    expect(screen.getByTestId("journal-empty-illustration")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: /journal is empty/i }),
    ).toBeInTheDocument();
    expect(screen.getByText(/what did you learn today/i)).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /write your first entry/i }),
    ).toBeInTheDocument();
  });

  it("calls onWriteFirstEntry when the action is clicked", () => {
    const onWriteFirstEntry = vi.fn();
    render(
      <LearningJournalEmptyState onWriteFirstEntry={onWriteFirstEntry} />,
    );

    fireEvent.click(
      screen.getByRole("button", { name: /write your first entry/i }),
    );
    expect(onWriteFirstEntry).toHaveBeenCalledTimes(1);
  });

  it("renders without a handler", () => {
    render(<LearningJournalEmptyState />);
    fireEvent.click(
      screen.getByRole("button", { name: /write your first entry/i }),
    );
    expect(
      screen.getByRole("region", { name: /no journal entries yet/i }),
    ).toBeInTheDocument();
  });
});
