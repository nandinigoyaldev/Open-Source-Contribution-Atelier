import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { SearchWithFilters } from "../components/Search/SearchWithFilters";

const results = Array.from({ length: 11 }, (_, i) => ({
  id: String(i),
  title: `Lesson ${i + 1}`,
  description: "Practice",
  category: "Git",
  tags: [],
}));

function renderSearch() {
  render(
    <MemoryRouter>
      <SearchWithFilters results={results} />
    </MemoryRouter>,
  );
  return userEvent.setup();
}

describe("Search result pagination", () => {
  afterEach(cleanup);

  it("focuses the results heading after keyboard navigation in both directions", async () => {
    const user = renderSearch();
    const next = screen.getByRole("button", { name: "Next" });
    next.focus();
    await user.keyboard("{Enter}");
    expect(screen.getByText("Lesson 6")).toBeInTheDocument();
    expect(screen.queryByText("Lesson 1")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2 })).toHaveFocus();

    await user.tab();
    expect(screen.getByRole("button", { name: "Previous" })).toHaveFocus();
    await user.keyboard(" ");
    expect(screen.getByText("Lesson 1")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2 })).toHaveFocus();
  });

  it("keeps pointer navigation on the controls and stops at the last page", async () => {
    const user = renderSearch();
    const next = screen.getByRole("button", { name: "Next" });
    await user.click(next);
    expect(next).toHaveFocus();
    await user.click(next);
    expect(screen.getByText("Lesson 11")).toBeInTheDocument();
    expect(next).toBeDisabled();
    expect(screen.getByRole("heading", { level: 2 })).not.toHaveFocus();
  });

  it("resets to page one when a new query is submitted without stealing focus", async () => {
    const user = renderSearch();
    await user.click(screen.getByRole("button", { name: "Next" }));
    const input = screen.getByRole("textbox", { name: "Search" });
    await user.type(input, "git{Enter}");
    expect(screen.getByText("Lesson 1")).toBeInTheDocument();
    expect(input).toHaveFocus();
  });

  it("hides pagination for a single page", () => {
    render(
      <MemoryRouter>
        <SearchWithFilters results={results.slice(0, 5)} />
      </MemoryRouter>,
    );
    expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
  });
});
