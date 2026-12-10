import { render, screen, cleanup, fireEvent } from "@testing-library/react";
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

    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(
      screen.getByText(/Protects your daily activity streak/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Effect: 1 Day Streak Shield/),
    ).toBeInTheDocument();
    expect(screen.getByText("500 XP")).toBeInTheDocument();
    expect(screen.getByText("350 XP")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Confirm Unlock" }),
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
});
