import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { StudyGroupCard, getCapacityState } from "./StudyGroupCard";

const baseGroup = {
  id: 1,
  name: "React Beginners",
  description: "Learn React together",
  member_count: 12,
  max_members: 50,
};

describe("getCapacityState", () => {
  it("reports an available group", () => {
    expect(getCapacityState(12, 50)).toMatchObject({
      joined: 12,
      limit: 50,
      isFull: false,
      isAlmostFull: false,
    });
  });

  it("reports an almost-full group at 90% capacity", () => {
    expect(getCapacityState(45, 50).isAlmostFull).toBe(true);
    expect(getCapacityState(44, 50).isAlmostFull).toBe(false);
  });

  it("reports a full group and caps the ratio at 1", () => {
    const state = getCapacityState(55, 50);
    expect(state.isFull).toBe(true);
    expect(state.ratio).toBe(1);
  });
});

describe("StudyGroupCard", () => {
  it("shows joined / limit from the API counts with a progress indicator", () => {
    render(<StudyGroupCard group={baseGroup} />);
    expect(screen.getByText("12 / 50 members")).toBeInTheDocument();
    const bar = screen.getByRole("progressbar");
    expect(bar).toHaveAttribute("aria-valuenow", "12");
    expect(bar).toHaveAttribute("aria-valuemax", "50");
    expect(screen.getByTestId("capacity-fill")).toHaveStyle({
      width: "24%",
    });
  });

  it("lets learners join an available group", () => {
    const onJoin = vi.fn();
    render(<StudyGroupCard group={baseGroup} onJoin={onJoin} />);
    const button = screen.getByRole("button", { name: "Join group" });
    expect(button).toBeEnabled();
    fireEvent.click(button);
    expect(onJoin).toHaveBeenCalledWith(baseGroup);
  });

  it("labels an almost-full group but still allows joining", () => {
    render(
      <StudyGroupCard
        group={{ ...baseGroup, member_count: 46, max_members: 50 }}
      />,
    );
    expect(screen.getByText("Almost full")).toBeInTheDocument();
    expect(screen.getByText("46 / 50 members")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Join group" })).toBeEnabled();
  });

  it("labels a full group and disables joining with an explanatory tooltip", () => {
    const onJoin = vi.fn();
    render(
      <StudyGroupCard
        group={{ ...baseGroup, member_count: 50, max_members: 50 }}
        onJoin={onJoin}
      />,
    );
    expect(screen.getByText("50 / 50 members")).toBeInTheDocument();
    const button = screen.getByRole("button", { name: "Full" });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("title", "This group is full");
    fireEvent.click(button);
    expect(onJoin).not.toHaveBeenCalled();
  });
});
