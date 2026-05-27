/**
 * Preview page tests
 *
 * Checks:
 * - Terraform code is displayed in the file viewer
 * - File selector (select element) renders with main.tf
 * - AWS connection selector appears when connections exist
 * - SSE stream is auto-triggered when connection is available
 * - SSE output events are displayed in the terminal
 * - Plan summary (add/change/destroy counts) appears after stream completes
 * - "Deploy to AWS" button navigates to /deploy with correct params
 * - Error when no terraformId param
 * - ConnectionEmptyState shows when no AWS connections (connect-aws link bug check)
 * - Plan validation error is surfaced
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

const PLAN_ID = "plan-preview-001";

function mockPlanApi(page: Parameters<typeof mockBackend>[0]) {
  return mockBackend(page, `${API}/api/terraform/${PLAN_ID}`, {
    body: fakeTerraformPlan(PLAN_ID),
  });
}

function mockSseStream(page: Parameters<typeof mockBackend>[0]) {
  const events = [
    { type: "status", message: "Starting terraform plan..." },
    { type: "init_start", message: "Initializing..." },
    { type: "output", line: "Terraform will perform the following actions:", line_type: "info" },
    { type: "output", line: "  + create aws_s3_bucket.example", line_type: "create" },
    { type: "summary", add: 1, change: 0, destroy: 0 },
    { type: "complete", success: true },
  ];
  return page.route(`${API}/api/terraform-plan-stream**`, (route) => {
    route.fulfill({
      status: 200,
      contentType: "text/event-stream",
      body: buildSseBody(events),
    });
  });
}

function abortSseStream(page: Parameters<typeof mockBackend>[0]) {
  return page.route(`${API}/api/terraform-plan-stream**`, (route) => route.abort("failed"));
}

test.describe("Preview page – no terraformId", () => {
  test("shows error or redirects when terraformId is missing", async ({ page }) => {
    await loginAs(page);
    await mockConnectedAws(page);
    await page.goto("/preview");
    // Should show an error state or redirect — not crash
    await page.waitForTimeout(2000);
    const bodyText = await page.textContent("body");
    expect(bodyText).toBeDefined();
    // Must not show a blank white page or unhandled error
    expect(bodyText!.length).toBeGreaterThan(50);
  });
});

test.describe("Preview page – with plan data (no SSE)", () => {
  test.beforeEach(async ({ page }) => {
    await loginAs(page);
    await mockConnectedAws(page);
    await mockPlanApi(page);
    // Abort the SSE stream so it doesn't block non-SSE tests
    await abortSseStream(page);
    await page.goto(`/preview?terraformId=${PLAN_ID}`);
  });

  test("displays the Terraform code in the file viewer", async ({ page }) => {
    await expect(page.getByText(/aws_s3_bucket/i)).toBeVisible({ timeout: 6000 });
  });

  test("file selector shows main.tf option", async ({ page }) => {
    // File viewer uses a <select> element (not tabs)
    const fileSelect = page.locator("select").last();
    await expect(fileSelect).toBeVisible({ timeout: 5000 });
    const options = await fileSelect.locator("option").allTextContents();
    expect(options.some((o) => o.includes("main.tf"))).toBe(true);
  });

  test("AWS connection selector is rendered", async ({ page }) => {
    // The AWS connection select should be visible
    const selects = page.locator("select");
    await expect(selects.first()).toBeVisible({ timeout: 5000 });
  });
});

test.describe("Preview page – SSE stream tests", () => {
  test("SSE stream output appears in terminal when connection is present", async ({ page }) => {
    await loginAs(page);
    await mockConnectedAws(page);
    await mockPlanApi(page);
    // Set up SSE mock BEFORE navigating so it catches the auto-triggered stream
    await mockSseStream(page);
    await page.goto(`/preview?terraformId=${PLAN_ID}`);
    // Terminal output should appear (stream auto-starts with connected account)
    await expect(page.getByText(/terraform will perform/i)).toBeVisible({ timeout: 10000 });
  });

  test("plan summary counts appear after stream completes", async ({ page }) => {
    await loginAs(page);
    await mockConnectedAws(page);
    await mockPlanApi(page);
    await mockSseStream(page);
    await page.goto(`/preview?terraformId=${PLAN_ID}`);
    // Wait for summary — 1 resource to add (+1)
    await expect(page.getByText(/\+1/).first()).toBeVisible({ timeout: 10000 });
  });

  test("Deploy to AWS button is visible after plan stream completes", async ({ page }) => {
    await loginAs(page);
    await mockConnectedAws(page);
    await mockPlanApi(page);
    await mockSseStream(page);
    await page.goto(`/preview?terraformId=${PLAN_ID}`);
    await expect(page.getByRole("button", { name: /deploy to aws/i })).toBeVisible({ timeout: 12000 });
  });

  test("Deploy to AWS button navigates to /deploy with correct params", async ({ page }) => {
    await loginAs(page);
    await mockConnectedAws(page);
    await mockPlanApi(page);
    await mockSseStream(page);
    await page.goto(`/preview?terraformId=${PLAN_ID}`);
    const deployBtn = await page.waitForSelector('button:has-text("Deploy to AWS")', {
      timeout: 12000,
    });
    await deployBtn.click();
    await page.waitForURL("**/deploy**", { timeout: 5000 });
    const url = page.url();
    expect(url).toContain("terraformId=");
    expect(url).toContain("awsConnectionId=");
  });
});

test.describe("Preview page – no AWS connections", () => {
  test("shows ConnectionEmptyState with a connect button (not /aws-integration bug)", async ({ page }) => {
    await loginAs(page);
    await mockNoAwsConnections(page);
    await mockBackend(page, `${API}/api/terraform/${PLAN_ID}`, {
      body: fakeTerraformPlan(PLAN_ID),
    });
    await abortSseStream(page);
    await page.goto(`/preview?terraformId=${PLAN_ID}`);

    // The empty state "Connect AWS" button should be visible
    // It uses router.push('/connect-aws') via onConnect prop (button, not link)
    const connectBtn = await page.waitForSelector(
      'button:has-text("Connect"), a[href*="connect-aws"]',
      { timeout: 6000 }
    );
    expect(connectBtn).toBeTruthy();
  });
});

test.describe("Preview page – plan with validation error", () => {
  test("displays the validation error from the plan", async ({ page }) => {
    await loginAs(page);
    await mockConnectedAws(page);
    const invalidPlan = {
      ...fakeTerraformPlan(PLAN_ID),
      validation: {
        valid: false,
        errors: 'Error: An argument named "bad_arg" is not expected here.',
      },
    };
    await mockBackend(page, `${API}/api/terraform/${PLAN_ID}`, { body: invalidPlan });
    await abortSseStream(page);
    await page.goto(`/preview?terraformId=${PLAN_ID}`);
    await expect(page.getByText(/bad_arg|validation.*error|validate reported/i).first()).toBeVisible({ timeout: 6000 });
  });
});
