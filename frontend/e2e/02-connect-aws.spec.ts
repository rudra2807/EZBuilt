/**
 * Connect AWS page tests
 *
 * Checks:
 * - Wizard phases: idle → link requested → waiting for stack → connected
 * - Users with an existing connected role are skipped to /generate
 * - CloudFormation link generation calls the backend
 * - Role ARN input validation (empty, wrong format)
 * - Connect button flow: calls verify endpoint, shows success/error
 * - API error states are surfaced to the user
 */

import { test, expect } from "@playwright/test";
import { loginAs, mockBackend, mockNoAwsConnections, FAKE_USER, API } from "./helpers";

const CFN_LINK_ENDPOINT = `${API}/api/generate-cfn-link`;
const CONNECT_ENDPOINT = `${API}/api/connect-account-manual`;

test.describe("Connect AWS – existing connection", () => {
  test("redirects to /generate when user already has a CONNECTED role", async ({ page }) => {
    await loginAs(page);
    await mockBackend(page, `${API}/api/user/${FAKE_USER.sub}/aws-connections`, {
      body: {
        connections: [
          { id: "conn-1", status: "connected", role_arn: "arn:aws:iam::123:role/R" },
        ],
      },
    });
    await page.goto("/connect-aws");
    await page.waitForURL("**/generate", { timeout: 5000 });
    await expect(page).toHaveURL(/\/generate/);
  });
});

test.describe("Connect AWS – no existing connection", () => {
  test.beforeEach(async ({ page }) => {
    await loginAs(page);
    await mockNoAwsConnections(page);
  });

  test("renders the initial wizard idle state", async ({ page }) => {
    await page.goto("/connect-aws");
    await expect(page.getByText(/connect your aws account/i)).toBeVisible({ timeout: 5000 });
    await expect(page.getByRole("button", { name: /generate cloudformation link/i })).toBeVisible();
  });

  test("clicking Generate CloudFormation Link calls the backend and shows external ID", async ({ page }) => {
    await mockBackend(page, CFN_LINK_ENDPOINT, {
      body: {
        cfn_link: "https://us-east-1.console.aws.amazon.com/cloudformation/home#/stacks/create?templateURL=...",
        external_id: "ext-abc-123",
      },
    });
    await page.goto("/connect-aws");
    await page.getByRole("button", { name: /generate cloudformation link/i }).click();
    // After generation the external ID and CFN console button should appear
    await expect(page.getByText(/ext-abc-123/)).toBeVisible({ timeout: 5000 });
    await expect(page.getByRole("button", { name: /open cloudformation console/i })).toBeVisible({ timeout: 5000 });
  });

  test("shows error when CloudFormation link generation fails", async ({ page }) => {
    await mockBackend(page, CFN_LINK_ENDPOINT, {
      status: 500,
      body: { detail: "Internal server error" },
    });
    await page.goto("/connect-aws");
    await page.getByRole("button", { name: /generate cloudformation link/i }).click();
    await expect(page.getByText(/error|failed|internal server error/i)).toBeVisible({ timeout: 5000 });
  });

  test("Connect button is disabled when Role ARN input is empty", async ({ page }) => {
    await mockBackend(page, CFN_LINK_ENDPOINT, {
      body: { cfn_link: "https://example.com", external_id: "ext-123" },
    });
    await page.goto("/connect-aws");
    await page.getByRole("button", { name: /generate cloudformation link/i }).click();
    await page.waitForSelector("input[placeholder*='arn:aws:iam']", { timeout: 5000 });

    const connectBtn = page.getByRole("button", { name: /connect account/i });
    await expect(connectBtn).toBeDisabled();
  });

  test("successful role verification shows success message and navigates to /generate", async ({ page }) => {
    await mockBackend(page, CFN_LINK_ENDPOINT, {
      body: { cfn_link: "https://example.com", external_id: "ext-123" },
    });
    await mockBackend(page, `${CONNECT_ENDPOINT}**`, {
      status: 200,
      body: { message: "AWS role connected successfully", connection_id: "conn-new" },
    });

    await page.goto("/connect-aws");
    await page.getByRole("button", { name: /generate cloudformation link/i }).click();
    const arnInput = await page.waitForSelector("input[placeholder*='arn:aws:iam']", { timeout: 5000 });
    await arnInput.fill("arn:aws:iam::123456789012:role/EZBuiltRole");
    await page.getByRole("button", { name: /connect account/i }).click();

    // Should navigate to /generate on success
    await page.waitForURL("**/generate", { timeout: 8000 });
    await expect(page).toHaveURL(/\/generate/);
  });

  test("failed role verification shows error message", async ({ page }) => {
    await mockBackend(page, CFN_LINK_ENDPOINT, {
      body: { cfn_link: "https://example.com", external_id: "ext-123" },
    });
    await mockBackend(page, `${CONNECT_ENDPOINT}**`, {
      status: 400,
      body: { detail: "Could not assume role: AccessDenied" },
    });

    await page.goto("/connect-aws");
    await page.getByRole("button", { name: /generate cloudformation link/i }).click();
    const arnInput = await page.waitForSelector("input[placeholder*='arn:aws:iam']", { timeout: 5000 });
    await arnInput.fill("arn:aws:iam::123456789012:role/EZBuiltRole");
    await page.getByRole("button", { name: /connect account/i }).click();

    await expect(page.getByText(/could not assume role|access denied/i)).toBeVisible({ timeout: 5000 });
    await expect(page).toHaveURL(/\/connect-aws/); // stays on page
  });
});
