import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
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

function CurrentPath() {
  return <p data-testid="path">{useLocation().pathname}</p>;
}

function renderSearch() {
  render(
    <MemoryRouter initialEntries={["/challenges"]}>
      <Routes>
        <Route path="/challenges" element={<ChallengePage />} />
        <Route path="*" element={<CurrentPath />} />
      </Routes>
    </MemoryRouter>,
  );
  const input = screen.getByRole("combobox", { name: /search challenges/i });
  act(() => input.focus());
  return input;
}

// Scoped to the results, because the category <select> has options too.
const resultsList = () =>
  screen.queryByRole("listbox", { name: /challenge results/i });
const options = () => {
  const list = resultsList();
  return list ? within(list).getAllByRole("option") : [];
};
const activeOption = () => {
  const list = resultsList();
  return list ? within(list).queryByRole("option", { selected: true }) : null;
};
const press = (key: string, init: KeyboardEventInit = {}) =>
  fireEvent.keyDown(
    screen.getByRole("combobox", { name: /search challenges/i }),
    { key, ...init },
  );
const typeQuery = (value: string) =>
  fireEvent.change(
    screen.getByRole("combobox", { name: /search challenges/i }),
    { target: { value } },
  );

describe("Challenge search keyboard navigation", () => {
  beforeEach(() => {
    localStorage.clear();
    Element.prototype.scrollIntoView = vi.fn();
  });

  it("links the search field to a listbox of the results", () => {
    const input = renderSearch();
    const listbox = screen.getByRole("listbox", { name: /challenge results/i });

    expect(input).toHaveAttribute("aria-controls", listbox.id);
    expect(input).toHaveAttribute("aria-expanded", "true");
    expect(input).not.toHaveAttribute("aria-activedescendant");
    expect(options().length).toBeGreaterThan(1);
    expect(activeOption()).toBeNull();
    expect(options()[0]).toHaveAccessibleName(/merge conflict resolution/i);
    expect(options()[0]).toHaveAccessibleDescription(
      /intermediate.*conflict resolution.*resolve complex git merge/i,
    );
    expect(screen.getByRole("status")).toHaveTextContent(
      `${options().length} drills found`,
    );
  });

  it("moves the active option with Up and Down and keeps focus in the field", () => {
    const input = renderSearch();
    const all = options();

    press("ArrowDown");
    expect(activeOption()).toBe(all[0]);
    expect(input).toHaveAttribute("aria-activedescendant", all[0].id);
    expect(Element.prototype.scrollIntoView).toHaveBeenCalledWith({
      block: "nearest",
    });

    press("ArrowDown");
    expect(activeOption()).toBe(all[1]);
    press("ArrowUp");
    expect(activeOption()).toBe(all[0]);

    // Wraps around at both ends.
    press("ArrowUp");
    expect(activeOption()).toBe(all[all.length - 1]);
    press("ArrowDown");
    expect(activeOption()).toBe(all[0]);

    expect(document.activeElement).toBe(input);
  });

  it("starts from the last result when Up is pressed first", () => {
    renderSearch();
    press("ArrowUp");
    expect(activeOption()).toBe(options()[options().length - 1]);
  });

  it("leaves modified keys and IME input to the text field", () => {
    renderSearch();
    press("ArrowDown", { shiftKey: true });
    press("ArrowDown", { altKey: true });
    expect(activeOption()).toBeNull();

    press("ArrowDown");
    press("Enter", { isComposing: true });
    expect(screen.queryByTestId("path")).toBeNull();
  });

  it("opens the active challenge on Enter", () => {
    renderSearch();

    // Nothing is highlighted yet, so Enter does nothing.
    press("Enter");
    expect(screen.queryByTestId("path")).toBeNull();

    press("ArrowDown");
    press("ArrowDown");
    press("Enter");
    expect(screen.getByTestId("path")).toHaveTextContent("/git-rebase");
  });

  it("clears the highlight on Escape", () => {
    const input = renderSearch();
    press("ArrowDown");
    press("Escape");

    expect(activeOption()).toBeNull();
    expect(input).not.toHaveAttribute("aria-activedescendant");
    expect(document.activeElement).toBe(input);
  });

  it("brings focus back to the search field on Escape from a result", () => {
    const input = renderSearch();
    const third = options()[2];
    const quickDrill = screen.getAllByRole("button", {
      name: /quick drill/i,
    })[2];

    act(() => quickDrill.focus());
    fireEvent.keyDown(quickDrill, { key: "Escape" });

    expect(document.activeElement).toBe(input);
    expect(activeOption()).toBe(third);

    // Up/Down carry on from that card.
    press("ArrowDown");
    expect(activeOption()).toBe(options()[3]);
  });

  it("does not pull focus out of an open Quick Drill on Escape", () => {
    renderSearch();
    const quickDrill = screen.getAllByRole("button", {
      name: /quick drill/i,
    })[0];

    act(() => quickDrill.focus());
    fireEvent.click(quickDrill);
    fireEvent.keyDown(quickDrill, { key: "Escape" });

    expect(document.activeElement).toBe(quickDrill);
    expect(activeOption()).toBeNull();
  });

  it("handles a search with no results", () => {
    const input = renderSearch();
    typeQuery("no-such-drill");

    expect(screen.queryByRole("listbox")).toBeNull();
    expect(options()).toHaveLength(0);
    expect(input).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByRole("status")).toHaveTextContent(
      "No matching drills found",
    );
    expect(screen.getByText(/try loosening your search/i)).toBeInTheDocument();

    press("ArrowDown");
    press("ArrowUp");
    press("Enter");
    expect(input).not.toHaveAttribute("aria-activedescendant");
    expect(screen.queryByTestId("path")).toBeNull();
  });

  it("keeps the active challenge while filtering and drops it once it is filtered out", () => {
    const input = renderSearch();
    press("ArrowDown");
    press("ArrowDown");
    press("ArrowDown");
    expect(activeOption()).toHaveAccessibleName(/git bisect/i);

    typeQuery("bisect");
    expect(options()).toHaveLength(1);
    expect(activeOption()).toHaveAccessibleName(/git bisect/i);
    expect(activeOption()).toHaveAttribute("aria-posinset", "1");
    expect(input).toHaveAttribute("aria-activedescendant", activeOption()?.id);
    expect(screen.getByRole("status")).toHaveTextContent("1 drill found");

    typeQuery("rebase");
    expect(activeOption()).toBeNull();
    expect(input).not.toHaveAttribute("aria-activedescendant");

    // Widening the search again does not bring the old highlight back.
    typeQuery("");
    expect(activeOption()).toBeNull();

    press("ArrowDown");
    expect(activeOption()).toBe(options()[0]);
  });

  it("clears the highlight when focus leaves the search field", () => {
    const input = renderSearch();
    press("ArrowDown");
    act(() => input.blur());
    expect(activeOption()).toBeNull();
  });

  it("keeps the card buttons working with the mouse", () => {
    renderSearch();
    fireEvent.click(
      screen.getAllByRole("button", { name: /open simulator/i })[1],
    );
    expect(screen.getByTestId("path")).toHaveTextContent("/git-rebase");
  });
});
