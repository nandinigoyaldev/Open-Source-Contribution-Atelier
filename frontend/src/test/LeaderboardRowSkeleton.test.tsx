import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import {
  LeaderboardRowSkeleton,
  LeaderboardRowsSkeleton,
} from "../components/ui/LeaderboardRowSkeleton";

describe("LeaderboardRowSkeleton", () => {
  it("renders an accessible-hidden row with six animated placeholders", () => {
    const { container } = render(<LeaderboardRowSkeleton />);
    const row = container.firstElementChild;

    expect(row).toHaveAttribute("aria-hidden", "true");
    expect(row).toHaveClass("flex", "w-full");
    expect(row?.querySelectorAll(".animate-pulse")).toHaveLength(6);
  });
});

describe("LeaderboardRowsSkeleton", () => {
  it("renders ten accessible-hidden animated rows while loading", () => {
    const { getByRole, container } = render(<LeaderboardRowsSkeleton />);

    expect(getByRole("status")).toHaveAttribute("aria-busy", "true");
    expect(getByRole("status")).toHaveAttribute("aria-label", "Loading leaderboard");
    expect(container.querySelectorAll('[aria-hidden="true"]')).toHaveLength(10);
    expect(container.querySelectorAll(".animate-pulse")).toHaveLength(60);
  });
});
