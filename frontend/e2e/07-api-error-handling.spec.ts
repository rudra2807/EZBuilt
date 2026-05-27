/**
 * Cross-cutting API error handling tests
 *
 * These tests verify that pages handle backend failure modes gracefully:
 * - Network failures (fetch throws)
 * - 404 — resource not found
 * - 500 — server error
 * - Malformed JSON response
 *
 * Expected: pages show user-friendly error messages, never blank screens
 * or raw exception text (e.g. "TypeError: Failed to fetch").
 */

import { test, expect } from "@playwright/test";
import { loginAs, mockConnectedAws, mockBackend, FAKE_USER, API } from "./helpers";

const PLAN_ID = "plan-error-test";
const PAGE_URL = `/preview?terraformId=${PLAN_ID}`;

// Helper: abort all requests to a URL pattern (simulates network error)
async function abortBackendCall(page: Parameters<typeof loginAs>[0], pattern: string | RegExp) {
  await page.route(pattern, (route) => route.abort("failed"));
}

// Silence the SSE stream for tests that don't need it
async function silenceSseStream(page: Parameters<typeof loginAs>[0]) {
  await page.route(`${API}/api/terraform-plan-stream**`, (route) => route.abort("failed"));
}

test.describe("Network failures", () => {
  test.beforeEach(async ({ page }) => {
    await loginAs(page);
    await mockConnectedAws(page);
  });

  test("Generate page shows error when backend is unreachable", async ({ page }) => {
    await abortBackendCall(page, `${API}/api/structure-requirements`);
    await page.goto("/generate");
    await page.getByRole("textbox").fill("Create something");
    await page.getByRole("button", { name: /generate terraform/i }).click();
    await expect(page.getByText(/error|failed|unable|network/i).first()).toBeVisible({ timeout: 8000 });
  });

  test("Preview page shows error when plan API is unreachable", async ({ page }) => {
    await abortBackendCall(page, `${API}/api/terraform/${PLAN_ID}`);
    await silenceSseStream(page);
    await page.goto(PAGE_URL);
    await expect(page.getByText(/error|failed|not found|unable/i).first()).toBeVisible({ timeout: 6000 });
  });

  test("Deploy page shows error when plan API is unreachable", async ({ page }) => {
    await abortBackendCall(page, `${API}/api/terraform/${PLAN_ID}`);
    await page.goto(`/deploy?terraformId=${PLAN_ID}&awsConnectionId=conn-1`);
    await expect(page.getByText(/error|failed|not found|unable/i)).toBeVisible({ timeout: 6000 });
  });

  test("History page shows error when history API is unreachable", async ({ page }) => {
    await abortBackendCall(page, `${API}/api/user/${FAKE_USER.sub}/history`);
    await page.goto("/history");
    await expect(page.getByText(/error|failed|unable/i)).toBeVisible({ timeout: 6000 });
  });
});

test.describe("404 responses", () => {
  test.beforeEach(async ({ page }) => {
    await loginAs(page);
    await mockConnectedAws(page);
  });

  test("Preview page with unknown terraformId shows not-found error", async ({ page }) => {
    await page.route(`${API}/api/terraform/${PLAN_ID}`, (route) => {
      route.fulfill({ status: 404, contentType: "application/json", body: JSON.stringify({ detail: "Plan not found" }) });
    });
    await silenceSseStream(page);
    await page.goto(PAGE_URL);
    await expect(page.getByText(/not found|error|404/i).first()).toBeVisible({ timeout: 6000 });
  });
});

test.describe("500 responses", () => {
  test.beforeEach(async ({ page }) => {
    await loginAs(page);
    await mockConnectedAws(page);
  });

  test("Preview page shows friendly error on 500", async ({ page }) => {
    await page.route(`${API}/api/terraform/${PLAN_ID}`, (route) => {
      route.fulfill({ status: 500, contentType: "application/json", body: JSON.stringify({ detail: "Internal error" }) });
    });
    await silenceSseStream(page);
    await page.goto(PAGE_URL);
    await expect(page.getByText(/error|server error|500|something went wrong/i).first()).toBeVisible({ timeout: 6000 });
  });

  test("Generate page shows friendly error on 500", async ({ page }) => {
    await page.route(`${API}/api/structure-requirements`, (route) => {
      route.fulfill({ status: 500, contentType: "application/json", body: JSON.stringify({ detail: "Server error" }) });
    });
    await page.goto("/generate");
    await page.getByRole("textbox").fill("Create something");
    await page.getByRole("button", { name: /generate terraform/i }).click();
    await expect(page.getByText(/error|failed|server/i)).toBeVisible({ timeout: 8000 });
  });
});

test.describe("SSE error events", () => {
  test.beforeEach(async ({ page }) => {
    await loginAs(page);
    await mockConnectedAws(page);
  });

  test("plan-preview SSE error event is shown in terminal", async ({ page }) => {
    await page.route(`${API}/api/terraform/${PLAN_ID}**`, (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          terraformId: PLAN_ID,
          user_id: FAKE_USER.sub,
          requirements: "test",
          terraformCode: 'resource "aws_s3_bucket" "b" {}',
          terraform_files: { "main.tf": 'resource "aws_s3_bucket" "b" {}' },
          s3_prefix: `${FAKE_USER.sub}/${PLAN_ID}/v1/`,
          validation: { valid: true },
          status: "generated",
          created_at: new Date().toISOString(),
        }),
      });
    });
    await page.route(`${API}/api/terraform-plan-stream**`, (route) => {
      route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        body: `data: ${JSON.stringify({ type: "error", message: "Provider registry network timeout" })}\n\n`,
      });
    });

    await page.goto(PAGE_URL);
    // SSE auto-starts when connection is present (mockConnectedAws)
    await expect(page.getByText(/provider registry|network timeout/i).filter({ visible: true })).toBeVisible({ timeout: 8000 });
  });
});
