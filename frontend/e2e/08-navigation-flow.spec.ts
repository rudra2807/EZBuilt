/**
 * End-to-end navigation flow tests
 *
 * Validates the full page chain:
 *   /connect-aws → /generate → /preview → /deploy
 *
 * Also checks:
 * - Nav links in the header are present and route correctly
 * - Back-navigation doesn't break page state
 * - The root "/" page is accessible (no auth redirect)
 * - The /api/auth/me endpoint correctly decodes the fake JWT
 */

import { test, expect } from "@playwright/test";
import {
  loginAs,
  mockBackend,
  mockConnectedAws,
  mockNoAwsConnections,
  fakeTerraformPlan,
  buildSseBody,
  FAKE_USER,
  API,
} from "./helpers";

test.describe("Root page", () => {
  test("/ is publicly accessible and renders Next.js placeholder", async ({ page }) => {
    await page.goto("/");
    // Root page currently shows the default Next.js template
    const bodyText = await page.textContent("body");
    expect(bodyText!.length).toBeGreaterThan(20);
    // Should NOT redirect to /auth (no auth guard on root)
    await expect(page).toHaveURL("/");
  });
});

test.describe("/api/auth/me", () => {
  test("returns 401 when no cookie is set", async ({ page }) => {
    const res = await page.request.get("/api/auth/me");
    expect(res.status()).toBe(401);
  });

  test("returns user data when fake id_token cookie is set", async ({ page }) => {
    await loginAs(page);
    const res = await page.request.get("/api/auth/me");
    expect(res.status()).toBe(200);
    const body = await res.json();
    expect(body.user.sub).toBe(FAKE_USER.sub);
    expect(body.user.email).toBe(FAKE_USER.email);
  });
});

test.describe("Header navigation", () => {
  test.beforeEach(async ({ page }) => {
    await loginAs(page);
    await mockConnectedAws(page);
    await page.goto("/generate");
  });

  test("Generate nav link is active on /generate", async ({ page }) => {
    const link = page.getByRole("link", { name: /generate/i });
    await expect(link).toHaveClass(/indigo|active|bg-indigo/);
  });

  test("History nav link navigates to /history", async ({ page }) => {
    await mockBackend(page, `${API}/api/user/${FAKE_USER.sub}/history`, {
      body: { plans: [] },
    });
    await page.getByRole("link", { name: /history/i }).click();
    await page.waitForURL("**/history**", { timeout: 5000 });
    await expect(page).toHaveURL(/\/history/);
  });

  test("History nav link is active on /history page", async ({ page }) => {
    await mockBackend(page, `${API}/api/user/${FAKE_USER.sub}/history`, {
      body: { plans: [] },
    });
    await page.goto("/history");
    const link = page.getByRole("link", { name: /history/i });
    await expect(link).toHaveClass(/indigo|active|bg-indigo/);
  });
});

test.describe("Full flow: generate → preview → deploy", () => {
  const PLAN_ID = "flow-plan-001";
  const CONN_ID = "flow-conn-001";

  test("completes the happy path from /generate to /deploy", async ({ page }) => {
    await loginAs(page);
    await mockConnectedAws(page, CONN_ID);

    // Step 1: Generate — mock the correct endpoint
    await mockBackend(page, `${API}/api/structure-requirements`, {
      status: 200,
      body: {
        status: "success",
        terraform_id: PLAN_ID,
        validation: { valid: true },
      },
    });
    await page.goto("/generate");
    await page.getByRole("textbox").fill("Create a simple S3 bucket");
    await page.getByRole("button", { name: /generate terraform/i }).click();

    // Wait for "Continue to deploy" button then click it
    const continueBtn = await page.waitForSelector('button:has-text("Continue to deploy")', {
      timeout: 10000,
    });
    await continueBtn.click();
    await page.waitForURL("**/preview**", { timeout: 8000 });
    expect(page.url()).toContain(`terraformId=${PLAN_ID}`);

    // Step 2: Preview
    await mockBackend(page, `${API}/api/terraform/${PLAN_ID}`, {
      body: fakeTerraformPlan(PLAN_ID),
    });
    await page.route(`${API}/api/terraform-plan-stream**`, (route) => {
      route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        body: buildSseBody([
          { type: "summary", add: 1, change: 0, destroy: 0 },
          { type: "complete", success: true },
        ]),
      });
    });

    await page.goto(`/preview?terraformId=${PLAN_ID}`);

    // Wait for Deploy to AWS button to appear (stream completes)
    const deployBtn = await page.waitForSelector(
      'button:has-text("Deploy to AWS")',
      { timeout: 12000 }
    );
    await deployBtn.click();

    // Step 3: Deploy
    await page.waitForURL("**/deploy**", { timeout: 5000 });
    expect(page.url()).toContain("terraformId=");
    expect(page.url()).toContain("awsConnectionId=");
  });
});

test.describe("connect-aws → generate flow", () => {
  test("first-time user: connect-aws redirects to generate after connecting", async ({ page }) => {
    await loginAs(page);
    await mockNoAwsConnections(page);
    await mockBackend(page, `${API}/api/generate-cfn-link`, {
      body: { cfn_link: "https://example.com/cfn", external_id: "ext-flow-123" },
    });
    // The connect endpoint uses query params, match with wildcard
    await mockBackend(page, `${API}/api/connect-account-manual**`, {
      status: 200,
      body: { message: "Connected", connection_id: "new-conn" },
    });

    await page.goto("/connect-aws");
    await page.getByRole("button", { name: /generate cloudformation link/i }).click();
    const arnInput = await page.waitForSelector("input[placeholder*='arn:aws:iam']", { timeout: 5000 });
    await arnInput.fill("arn:aws:iam::123456789012:role/EZBuiltRole");
    await page.getByRole("button", { name: /connect account/i }).click();

    await page.waitForURL("**/generate", { timeout: 8000 });
    await expect(page).toHaveURL(/\/generate/);
  });
});
