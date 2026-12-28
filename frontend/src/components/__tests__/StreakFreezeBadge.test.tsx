import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { StreakFreezeBadge } from "../StreakFreezeBadge";

describe("StreakFreezeBadge", () => {
  it("shows remaining freezes before consumption", () => {
    render(<StreakFreezeBadge remainingFreezes={2} />);
    expect(screen.getByTestId("streak-freeze-badge").textContent).toContain("2 freezes left");
    expect(screen.queryByTestId("freeze-consumed-note")).toBeNull();
  });

  it("shows before and after count when a freeze is consumed", () => {
    render(<StreakFreezeBadge remainingFreezes={1} consumedToday freezesBefore={2} />);
    expect(screen.getByTestId("streak-freeze-badge").textContent).toContain("1 freeze left");
    expect(screen.getByTestId("freeze-consumed-note").textContent).toContain("was 2, 1 used");
  });
});
