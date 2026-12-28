import type { Page } from "@playwright/test";

export const DETERMINISTIC_PRICING_PLANS = {
  currency: "USD",
  billing_cycle: "monthly",
  plans: [
    {
      id: "free",
      name: "Free",
      price_monthly: 0,
      features: ["Up to 3 projects", "Community support"],
    },
    {
      id: "pro",
      name: "Pro",
      price_monthly: 19,
      features: ["Unlimited projects", "Priority support", "Advanced analytics"],
    },
    {
      id: "enterprise",
      name: "Enterprise",
      price_monthly: 79,
      features: ["SSO & SAML", "Dedicated SLA", "Custom integrations"],
    },
  ],
};

export async function mockPricingFixtures(page: Page): Promise<void> {
  await page.route("**/api/**/pricing**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(DETERMINISTIC_PRICING_PLANS),
    });
  });
}

export async function applyTheme(page: Page, theme: "light" | "dark"): Promise<void> {
  await page.emulateMedia({ colorScheme: theme });
  await page.addInitScript((selectedTheme) => {
    window.localStorage.setItem("theme", selectedTheme);
    document.documentElement.classList.toggle("dark", selectedTheme === "dark");
  }, theme);
}
