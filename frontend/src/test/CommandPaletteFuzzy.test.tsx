import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CommandPalette } from "../components/CommandPalette";

const navigate = vi.fn();
const shortcutMatches = vi.fn((e: KeyboardEvent) => e.ctrlKey && e.key === "k");
vi.mock("react-router-dom", () => ({ useNavigate: () => navigate }));
vi.mock("../hooks/useTheme", () => ({
  useTheme: () => ({ setTheme: vi.fn() }),
}));
vi.mock("../features/shortcuts/useCustomShortcuts", () => ({
  useCustomShortcuts: () => ({
    labels: () => ["Ctrl K"],
    matches: shortcutMatches,
  }),
}));
vi.mock("../hooks/useRecentCommands", () => ({
  useRecentCommands: () => ({ recentCommands: [], addRecentCommand: vi.fn() }),
}));

describe("command palette fuzzy search", () => {
  beforeEach(() => {
    navigate.mockClear();
    shortcutMatches.mockClear();
    Element.prototype.scrollIntoView = vi.fn();
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    );
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue({
          json: () =>
            Promise.resolve([
              {
                id: "lesson-1",
                slug: "intro",
                title: "Intro",
                subtitle: "",
                content: "Welcome",
                type: "lesson",
                hash: "",
              },
            ]),
        }),
    );
  });
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("highlights incomplete words and selects the filtered action with the keyboard", async () => {
    render(<CommandPalette />);
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    expect(shortcutMatches).toHaveBeenCalledTimes(1);
    const input = await screen.findByPlaceholderText(
      "Search pages, commands, and topics...",
    );
    fireEvent.change(input, { target: { value: "opn stngs" } });
    const option = await screen.findByRole("option", { name: /Open Settings/ });
    const highlighted = option.querySelectorAll("span.bg-\\[\\#FFCC00\\]");
    expect(
      Array.from(highlighted)
        .map((node) => node.textContent)
        .join(""),
    ).toContain("OpnStngs");
    await waitFor(() =>
      expect(
        screen.getByRole("option", { selected: true }),
      ).toBeInTheDocument(),
    );
    if (option.getAttribute("data-selected") !== "true") {
      fireEvent.keyDown(input, { key: "ArrowDown" });
    }
    expect(option).toHaveAttribute("data-selected", "true");
    fireEvent.keyDown(input, { key: "Enter" });
    expect(navigate).toHaveBeenCalledWith("/profile");
  });

  it("preserves empty and no-results states and tolerates regex metacharacters", async () => {
    render(<CommandPalette />);
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    expect(await screen.findByText("Pages")).toBeInTheDocument();
    const input = screen.getByPlaceholderText(
      "Search pages, commands, and topics...",
    );
    fireEvent.change(input, { target: { value: "[" } });
    const dialog = screen.getByRole("dialog", { name: "Command Palette" });
    expect(
      within(dialog).getByText('No matches found for "["'),
    ).toBeInTheDocument();
  });
  it("keeps equal-ranked actions in their original order and navigates that order", async () => {
    render(<CommandPalette />);
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const input = await screen.findByPlaceholderText("Search pages, commands, and topics...");
    fireEvent.change(input, { target: { value: "switch" } });
    const options = screen.getAllByRole("option");
    expect(options.map((option) => option.getAttribute("data-value"))).toEqual([
      "action-theme-light", "action-theme-dark", "action-theme-high-contrast",
    ]);
    await waitFor(() => expect(options[0]).toHaveAttribute("data-selected", "true"));
    fireEvent.keyDown(input, { key: "ArrowDown" });
    expect(options[1]).toHaveAttribute("data-selected", "true");
  });
});
