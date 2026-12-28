import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { OnboardingChecklist } from "../OnboardingChecklist";

describe("OnboardingChecklist", () => {
  it("renders partial completion with progress count and handles dismiss", () => {
    const onDismiss = vi.fn();
    render(
      <OnboardingChecklist
        data={{
          steps: [
            { id: "complete_profile", label: "Complete Profile", completed: true, completed_at: "2026-12-19T06:00:00Z" },
            { id: "first_lesson", label: "First Lesson", completed: false, completed_at: null },
          ],
          completed_count: 1,
          total_count: 2,
          all_completed: false,
          dismissed: false,
          visible: true,
        }}
        onDismiss={onDismiss}
      />
    );
    expect(screen.getByTestId("onboarding-checklist").textContent).toContain("1/2");
    fireEvent.click(screen.getByTestId("onboarding-dismiss-btn"));
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it("hides automatically when all steps are completed", () => {
    const { container } = render(
      <OnboardingChecklist
        data={{
          steps: [{ id: "complete_profile", completed: true, completed_at: "2026-12-19T06:00:00Z" }],
          completed_count: 1,
          total_count: 1,
          all_completed: true,
          dismissed: false,
          visible: false,
        }}
      />
    );
    expect(container.firstChild).toBeNull();
  });
});
