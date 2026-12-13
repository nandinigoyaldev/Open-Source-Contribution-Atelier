import {
  render,
  screen,
  cleanup,
  fireEvent,
  within,
} from "@testing-library/react";
import { describe, it, expect, beforeEach, vi } from "vitest";
import { ShopPage } from "../pages/ShopPage";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import React from "react";

// The mocked XP balance, adjustable per test.
const mockState = vi.hoisted(() => ({ totalXp: 500 }));

vi.mock("react-router-dom", () => ({
  Link: ({ children, to }: { children: React.ReactNode; to: string }) => (
    <a href={to}>{children}</a>
  ),
}));

vi.mock("../lib/api", () => ({
  fetchApi: vi.fn().mockImplementation((url: string) => {
    if (url.includes("/gamification/my-xp/")) {
      return Promise.resolve({ total_xp: mockState.totalXp });
    }
    return Promise.resolve([]);
  }),
}));

function renderWithQueryClient(ui: React.ReactElement) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
      },
    },
  });
  return render(
    <QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>,
  );
}

describe("ShopPage preview modal", () => {
  beforeEach(() => {
    cleanup();
    localStorage.clear();
    localStorage.setItem("equipped_shop_items", "[]");
    mockState.totalXp = 500;
    localStorage.setItem("user_custom_xp", "500");
  });

  it("opens a preview with description, effect and balances when a card is clicked", async () => {
    renderWithQueryClient(<ShopPage />);
    const card = await screen.findByTestId("shop-item-card-101");
    fireEvent.click(card);

    const dialog = screen.getByRole("dialog");
    expect(dialog).toBeInTheDocument();
    // Scope to the dialog: the card behind it shows the same
    // description, so an unscoped query would match twice.
    expect(
      within(dialog).getByText(/Protects your daily activity streak/),
    ).toBeInTheDocument();
    expect(
      within(dialog).getByText(/Effect: 1 Day Streak Shield/),
    ).toBeInTheDocument();
    expect(within(dialog).getByText("500 XP")).toBeInTheDocument();
    expect(within(dialog).getByText("350 XP")).toBeInTheDocument();
    expect(
      within(dialog).getByRole("button", { name: "Confirm Unlock" }),
    ).toBeEnabled();
  });

  it("blocks the purchase and shows the shortfall when XP is insufficient", async () => {
    mockState.totalXp = 100;
    localStorage.setItem("user_custom_xp", "100");
    renderWithQueryClient(<ShopPage />);
    const card = await screen.findByTestId("shop-item-card-101");
    fireEvent.click(card);

    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByText("Need 50 more XP")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Confirm Unlock" }),
    ).toBeDisabled();
  });

  it("returns focus to the card when the preview is closed", async () => {
    renderWithQueryClient(<ShopPage />);
    const card = await screen.findByTestId("shop-item-card-101");
    fireEvent.click(card);

    const dialog = screen.getByRole("dialog");
    expect(dialog).toContainElement(document.activeElement as HTMLElement);

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(document.activeElement).toBe(card);
  });

  it("closes the preview on Escape and returns focus to the card", async () => {
    renderWithQueryClient(<ShopPage />);
    const card = await screen.findByTestId("shop-item-card-101");
    fireEvent.click(card);
    expect(screen.getByRole("dialog")).toBeInTheDocument();

    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(document.activeElement).toBe(card);
  });

  it("blocks confirmation for an item the learner already owns", async () => {
    localStorage.setItem("purchased_shop_items", "[101]");
    renderWithQueryClient(<ShopPage />);
    const card = await screen.findByTestId("shop-item-card-101");
    fireEvent.click(card);

    const dialog = screen.getByRole("dialog");
    expect(
      within(dialog).getByText("You already own this item."),
    ).toBeInTheDocument();
    expect(
      within(dialog).getByRole("button", { name: "Already Owned" }),
    ).toBeDisabled();
  });

  it("keeps Tab focus inside the preview", async () => {
    renderWithQueryClient(<ShopPage />);
    const card = await screen.findByTestId("shop-item-card-101");
    fireEvent.click(card);

    const dialog = screen.getByRole("dialog");
    const closeButton = within(dialog).getByRole("button", {
      name: "Close preview",
    });
    const confirmButton = within(dialog).getByRole("button", {
      name: "Confirm Unlock",
    });

    confirmButton.focus();
    fireEvent.keyDown(document, { key: "Tab" });
    expect(document.activeElement).toBe(closeButton);

    fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(confirmButton);
  });

  it("returns focus to the card when opened from the Buy button", async () => {
    renderWithQueryClient(<ShopPage />);
    const card = await screen.findByTestId("shop-item-card-101");
    const buyButton = within(card).getByText("Buy Item").closest("button");
    expect(buyButton).not.toBeNull();
    fireEvent.click(buyButton as HTMLElement);
    expect(screen.getByRole("dialog")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    // The card, not the Buy button: after a purchase the button is
    // replaced by the owned indicator and cannot receive focus.
    expect(document.activeElement).toBe(card);
  });

  it("dismisses on backdrop mousedown but not on panel mousedown", async () => {
    renderWithQueryClient(<ShopPage />);
    const card = await screen.findByTestId("shop-item-card-101");
    fireEvent.click(card);

    const dialog = screen.getByRole("dialog");
    fireEvent.mouseDown(dialog);
    expect(screen.getByRole("dialog")).toBeInTheDocument();

    fireEvent.mouseDown(dialog.parentElement as HTMLElement);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    // Focus returns to the card and is not dropped to the body by
    // the backdrop mousedown's default focus change.
    expect(document.activeElement).toBe(card);
  });
});
