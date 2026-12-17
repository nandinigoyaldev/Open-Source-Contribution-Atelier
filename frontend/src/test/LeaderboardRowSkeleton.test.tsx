import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { LeaderboardRowSkeleton } from "../components/ui/LeaderboardRowSkeleton";

describe("LeaderboardRowSkeleton", () => {
  it("renders an accessible-hidden row with five animated placeholders", () => {
    const { container } = render(<LeaderboardRowSkeleton />);
    const row = container.firstElementChild;

    expect(row).toHaveAttribute("aria-hidden", "true");
    expect(row).toHaveClass("flex", "w-full");
    expect(row?.querySelectorAll(".animate-pulse")).toHaveLength(5);
  });
});
