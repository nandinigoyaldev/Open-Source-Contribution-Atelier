import { test, expect } from "@playwright/test";
import { compareScreenshot } from "../helpers/visual";

/**
 * Visual regression and navigation tests for the 404 page.
 */
test.describe("Not Found Page Layout", () => {
  test.beforeEach(async ({ page }) => {
    await page.goto("/this-route-does-not-exist");
  });

  test("full page layout matches baseline", async ({ page }) => {
    await compareScreenshot(page, "not-found-full");
  });

  test("supports keyboard navigation to home", async ({ page }) => {
    const searchLink = page.getByRole("link", {
      name: /search the atelier/i,
    });

    const homeLink = page.getByRole("link", {
      name: /back to home/i,
    });

    await searchLink.focus();
    await page.keyboard.press("Tab");

    await expect(homeLink).toBeFocused();

    await page.keyboard.press("Enter");

    await expect(page).toHaveURL("/");
  });

  test("supports browser back navigation", async ({ page }) => {
    await page.getByRole("link", {
      name: /back to home/i,
    }).click();

    await expect(page).toHaveURL("/");

    await page.goBack();

    await expect(page).toHaveURL("/this-route-does-not-exist");

    await expect(
      page.getByRole("heading", { level: 1 }),
    ).toHaveText("This corridor doesn't exist.");
  });
});