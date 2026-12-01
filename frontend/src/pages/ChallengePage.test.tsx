import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ChallengePage } from "./ChallengePage";

vi.mock("../features/auth/AuthContext", () => ({
  useAuth: () => ({ user: null }),
}));

function openFirstDrill() {
  render(
    <MemoryRouter>
      <ChallengePage />
    </MemoryRouter>,
  );
  fireEvent.click(screen.getAllByRole("button", { name: /quick drill/i })[0]);
}

const claim = () =>
  fireEvent.click(screen.getByRole("button", { name: /complete & claim/i }));

const completed = () =>
  JSON.parse(localStorage.getItem("osca_completed_challenges") ?? "[]");

describe("Quick Drill completion", () => {
  beforeEach(() => localStorage.clear());

  it("does not award XP for an untouched drill", () => {
    openFirstDrill();
    claim();

    expect(screen.getByRole("alert").textContent).toMatch(/edit the code/i);
    expect(completed()).toEqual([]);
  });

  it("awards XP once the drill is solved", () => {
    openFirstDrill();
    fireEvent.change(screen.getByLabelText(/editor workspace/i), {
      target: {
        value:
          'function formatUser(name: string, role = "contributor") { return `${name.trim().toUpperCase()} (${role})`; }',
      },
    });
    claim();

    expect(screen.queryByRole("alert")).toBeNull();
    expect(completed()).toEqual(["merge-conflict-rescue"]);
  });
});
