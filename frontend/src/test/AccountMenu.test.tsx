import React from "react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, cleanup, fireEvent } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { Navigation } from "../components/layout/Navigation";
import * as authContext from "../features/auth/AuthContext";
import { ThemeProvider } from "../context/ThemeContext";

vi.mock("../features/auth/AuthContext", () => ({
  useAuth: vi.fn(),
}));

vi.mock("../components/Search/LessonSearchModal", () => ({
  LessonSearchModal: () => <div data-testid="mock-search-modal" />,
}));

vi.mock("../features/notifications/NotificationContext", () => ({
  useNotifications: () => ({
    notifications: [],
    unreadCount: 0,
    markAsRead: vi.fn(),
    markAllAsRead: vi.fn(),
    isWsConnected: true,
    isPollingFallback: false,
  }),
}));

const MENU_LABELS = [
  "Profile",
  "Notifications",
  "Billing",
  "Invoices",
  "Webhooks",
  "Connected Apps",
];

function openAccountMenu() {
  vi.mocked(authContext.useAuth).mockReturnValue({
    user: {
      id: 1,
      username: "menu-tester",
      email: "menu@example.com",
      is_staff: false,
    } as any,
    isAuthenticated: true,
    isLoading: false,
    login: vi.fn(),
    logout: vi.fn(),
    checkUser: vi.fn(),
  });

  render(
    <ThemeProvider>
      <MemoryRouter>
        <Navigation />
      </MemoryRouter>
    </ThemeProvider>,
  );

  fireEvent.click(screen.getByText("menu-tester"));
}

describe("Account menu", () => {
  beforeEach(() => {
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      value: vi.fn().mockImplementation((query) => ({
        matches: false,
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(),
      })),
    });
  });

  afterEach(() => {
    cleanup();
  });

  it("lists every account page with its own icon", () => {
    openAccountMenu();

    const icons = MENU_LABELS.map((label) => {
      const link = screen.getByRole("link", { name: label });
      const svg = link.querySelector("svg");
      expect(svg, `${label} has an icon`).not.toBeNull();
      return Array.from(svg!.classList).find((c) => c.startsWith("lucide-"));
    });

    expect(icons.every(Boolean)).toBe(true);
    expect(new Set(icons).size).toBe(MENU_LABELS.length);
  });

  it("does not use the settings gear for the billing, invoice, webhook or notification pages", () => {
    openAccountMenu();

    for (const label of ["Notifications", "Billing", "Invoices", "Webhooks"]) {
      const svg = screen.getByRole("link", { name: label }).querySelector("svg");
      expect(svg!.classList.contains("lucide-settings")).toBe(false);
    }
  });

  it("pads the Logout button so it lines up with the links above it", () => {
    openAccountMenu();

    const logout = screen.getByRole("button", { name: /logout/i });
    const wrapper = logout.parentElement!;
    expect(wrapper.className).toContain("px-4");
    expect(wrapper.className).toContain("border-t");
  });
});
