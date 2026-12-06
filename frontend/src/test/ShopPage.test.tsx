import { render, screen, cleanup } from "@testing-library/react";
import { describe, it, expect, beforeEach, vi } from "vitest";
import { ShopPage } from "../pages/ShopPage";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import React from "react";
import { I18nextProvider } from "react-i18next";
import i18n from "../lib/i18n";
import userEvent from "@testing-library/user-event";

vi.mock("react-router-dom", () => ({
  Link: ({ children, to }: { children: React.ReactNode; to: string }) => (
    <a href={to}>{children}</a>
  ),
}));

vi.mock("../lib/api", () => ({
  fetchApi: vi.fn().mockImplementation((url: string) => {
    if (url.includes("/gamification/my-xp/")) {
      return Promise.resolve({ total_xp: 500 });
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
    <I18nextProvider i18n={i18n}>
      <QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>
    </I18nextProvider>,
  );
}

describe("ShopPage Tooltips & Requirements", () => {
  beforeEach(() => {
    // eslint-disable-next-line no-restricted-syntax
    vi.useRealTimers();
    cleanup();
    localStorage.clear();
    void i18n.changeLanguage("en");
    localStorage.setItem("equipped_shop_items", "[]");
    localStorage.setItem("user_custom_xp", "500");
  });

  it("renders store catalog header and XP balance", async () => {
    renderWithQueryClient(<ShopPage />);
    expect(await screen.findByText("XP Rewards Store")).toBeInTheDocument();
    expect(screen.getByText(/Store Catalog/i)).toBeInTheDocument();
  });

  it("does not list removed badge rewards", async () => {
    renderWithQueryClient(<ShopPage />);

    await screen.findByText("Title: Master Architect 🛠️");
    expect(
      screen.queryByText(/Diamond Contributor Badge|Vanguard Crest/i),
    ).not.toBeInTheDocument();
  });

  it("shows buy button for affordable items", async () => {
    renderWithQueryClient(<ShopPage />);

    const buyButtons = await screen.findAllByText("Buy Item");
    expect(buyButtons.length).toBeGreaterThan(0);
  });

  it("translates fallback items, requirements and purchase confirmation in Spanish", async () => {
    await i18n.changeLanguage("es");
    const user = userEvent.setup();
    renderWithQueryClient(<ShopPage />);

    expect(
      await screen.findByText("Tienda de recompensas XP"),
    ).toBeInTheDocument();
    expect(
      await screen.findByText("Protector de llama (congelación de racha)"),
    ).toBeInTheDocument();
    expect(screen.getAllByTitle(/Requiere 150 XP/).length).toBeGreaterThan(0);
    await user.click(screen.getAllByText("Comprar artículo")[0]);
    expect(
      screen.getByText(
        "¿Desbloquear Protector de llama (congelación de racha)?",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText(/Se descontarán/)).toHaveTextContent(
      "150 XP de tu saldo.",
    );
  });

  it("renders skeleton loaders with design system tokens during loading", () => {
    const queryClient = new QueryClient({
      defaultOptions: {
        queries: { retry: false },
      },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <ShopPage />
      </QueryClientProvider>,
    );

    const skeletonContainer = screen.getByTestId("shop-loading-skeleton");
    expect(skeletonContainer).toBeInTheDocument();

    const skeletons = skeletonContainer.querySelectorAll(".animate-shimmer");
    expect(skeletons.length).toBeGreaterThan(0);
  });
});
