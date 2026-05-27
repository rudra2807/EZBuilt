/**
 * Auth flow tests
 *
 * Checks:
 * - Unauthenticated visitors are redirected to /auth
 * - The sign-in page renders the Amazon login button
 * - URL error params are shown as an error banner
 * - After successful auth (cookie injected), the layout renders the user email
 * - Logout link is present for authenticated users
 */

import { test, expect } from "@playwright/test";
import { loginAs, mockConnectedAws, FAKE_USER } from "./helpers";

test.describe("Auth – unauthenticated access", () => {
  test("visiting /generate redirects to /auth when not logged in", async ({ page }) => {
    await page.goto("/generate");
    await page.waitForURL("**/auth**", { timeout: 5000 });
    await expect(page).toHaveURL(/\/auth/);
  });

  test("visiting /history redirects to /auth when not logged in", async ({ page }) => {
    await page.goto("/history");
    await page.waitForURL("**/auth**", { timeout: 5000 });
    await expect(page).toHaveURL(/\/auth/);
  });

  test("visiting /connect-aws redirects to /auth when not logged in", async ({ page }) => {
    await page.goto("/connect-aws");
    await page.waitForURL("**/auth**", { timeout: 5000 });
    await expect(page).toHaveURL(/\/auth/);
  });
});

test.describe("Auth page UI", () => {
  test("renders the EZBuilt branding and Amazon sign-in button", async ({ page }) => {
    await page.goto("/auth");
    await expect(page.getByText("EZBuilt Platform")).toBeVisible();
    await expect(page.getByRole("button", { name: /sign in with amazon/i })).toBeVisible();
  });

  test("sign-in button points to /api/auth/login", async ({ page }) => {
    await page.goto("/auth");
    // Clicking should navigate toward /api/auth/login (Cognito redirect)
    // We intercept the navigation so the test doesn't actually hit Cognito
    const [request] = await Promise.all([
      page.waitForRequest((r) => r.url().includes("/api/auth/login")),
      page.getByRole("button", { name: /sign in with amazon/i }).click(),
    ]);
    expect(request.url()).toContain("/api/auth/login");
  });

  test("shows error banner when ?error= query param is present", async ({ page }) => {
    await page.goto("/auth?error=token_exchange_failed&detail=Invalid+authorization+code");
    await expect(page.getByText(/invalid authorization code/i)).toBeVisible();
  });

  test("shows generic error when only ?error= is present with no detail", async ({ page }) => {
    await page.goto("/auth?error=missing_code");
    await expect(page.getByText(/missing_code/i)).toBeVisible();
  });
});

test.describe("Auth – authenticated user", () => {
  test.beforeEach(async ({ page }) => {
    await loginAs(page);
    await mockConnectedAws(page);
  });

  test("authenticated user visiting /auth is redirected to /connect-aws", async ({ page }) => {
    await page.goto("/auth");
    await page.waitForURL(/\/(connect-aws|generate)/, { timeout: 5000 });
    expect(page.url()).not.toContain("/auth");
  });

  test("authenticated layout shows user email in header", async ({ page }) => {
    await page.goto("/generate");
    // The layout renders the user email for all (app) pages
    await expect(page.getByText(FAKE_USER.email)).toBeVisible({ timeout: 5000 });
  });

  test("authenticated layout has a Logout button", async ({ page }) => {
    await page.goto("/generate");
    await expect(page.getByRole("button", { name: /logout/i })).toBeVisible({ timeout: 5000 });
  });
});
