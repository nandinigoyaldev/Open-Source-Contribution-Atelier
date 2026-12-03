import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { ContributorSandboxPage } from "./ContributorSandboxPage";

vi.mock("framer-motion", () => ({
  motion: {
    div: ({ children, initial, animate, exit, transition, ...props }: any) => (
      <div
        {...props}
        data-initial-y={initial.y ?? "none"}
        data-animate-y={animate.y}
        data-exit-y={exit.y ?? "none"}
        data-duration={transition?.duration}
      >
        {children}
      </div>
    ),
  },
  AnimatePresence: ({ children }: any) => <>{children}</>,
}));

afterEach(() => vi.unstubAllGlobals());

it("switches spatial transitions to opacity when the preference changes", () => {
  let matches = false;
  const listeners = new Set<() => void>();
  vi.stubGlobal("matchMedia", () => ({
    get matches() {
      return matches;
    },
    addEventListener: (_: string, listener: () => void) =>
      listeners.add(listener),
    removeEventListener: (_: string, listener: () => void) =>
      listeners.delete(listener),
  }));
  render(
    <MemoryRouter>
      <ContributorSandboxPage />
    </MemoryRouter>,
  );
  const step = screen
    .getByRole("heading", { name: /Step 1: Clone/ })
    .closest("[data-initial-y]");
  expect(step).toHaveAttribute("data-initial-y", "15");
  expect(step).toHaveAttribute("data-exit-y", "-15");
  act(() => {
    matches = true;
    listeners.forEach((listener) => listener());
  });
  expect(step).toHaveAttribute("data-initial-y", "none");
  expect(step).toHaveAttribute("data-exit-y", "none");
  expect(step).toHaveAttribute("data-duration", "0.15");
  const input = screen.getByPlaceholderText("Type clone...");
  fireEvent.change(input, { target: { value: "help" } });
  fireEvent.submit(input.closest("form")!);
  expect(screen.getByText(/Available commands:/)).toBeInTheDocument();
  act(() => {
    matches = false;
    listeners.forEach((listener) => listener());
  });
  expect(step).toHaveAttribute("data-initial-y", "15");
});
