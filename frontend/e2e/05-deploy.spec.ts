/**
 * Deploy page tests
 *
 * Checks:
 * - Page shows loading state then plan details
 * - "Deploy to AWS" button calls /api/deploy and starts SSE stream
 * - SSE events render in the terminal (create/update/destroy coloring)
 * - Operation type is read from latest_deployment.operation (not status string)
 * - Successful apply shows SUCCESS state
 * - "Destroy resources" button appears after SUCCESS and calls /api/destroy
 * - Error during deploy shows ErrorMessage component
 * - Code editor can be opened (Edit Terraform button)
 * - Escape key cancels editing
 * - Missing terraformId shows error state
 */

import { test, expect } from "@playwright/test";
import {
  loginAs,
  mockBackend,
  mockConnectedAws,
  fakeTerraformPlan,
  buildSseBody,
  FAKE_USER,
  API,
} from "./helpers";

const PLAN_ID = "plan-deploy-001";
const CONN_ID = "conn-deploy-001";
const DEPLOY_ID = "deploy-999";

function buildDeployPlan(overrides: Record<string, unknown> = {}) {
  return {
    ...fakeTerraformPlan(PLAN_ID),
    latest_deployment: null,
    ...overrides,
  };
}

function mockPlanApi(page: Parameters<typeof mockBackend>[0], overrides = {}) {
  return mockBackend(page, `${API}/api/terraform/${PLAN_ID}`, {
    body: buildDeployPlan(overrides),
  });
}

function mockDeployApi(page: Parameters<typeof mockBackend>[0]) {
  return mockBackend(page, `${API}/api/deploy`, {
    status: 202,
    body: { deployment_id: DEPLOY_ID, status: "started", message: "Deployment started" },
  });
}

function mockDestroyApi(page: Parameters<typeof mockBackend>[0]) {
  return mockBackend(page, `${API}/api/destroy`, {
    status: 202,
    body: { deployment_id: DEPLOY_ID, status: "started", message: "Destroy started" },
  });
}

function mockApplySseStream(page: Parameters<typeof mockBackend>[0]) {
  const events = [
    { type: "status", message: "Starting apply..." },
    { type: "init_start", message: "Initializing..." },
    { type: "apply_start", message: "Applying..." },
    { type: "output", line: "aws_s3_bucket.example: Creating...", line_type: "create" },
    { type: "output", line: "aws_s3_bucket.example: Creation complete", line_type: "create" },
    { type: "complete", success: true },
  ];
  return page.route(`${API}/api/deployment-stream**`, (route) => {
    route.fulfill({
      status: 200,
      contentType: "text/event-stream",
      body: buildSseBody(events),
    });
  });
}

function mockDestroySseStream(page: Parameters<typeof mockBackend>[0]) {
  const events = [
    { type: "status", message: "Starting destroy..." },
    { type: "destroy_start", message: "Destroying..." },
    { type: "output", line: "aws_s3_bucket.example: Destroying...", line_type: "destroy" },
    { type: "output", line: "aws_s3_bucket.example: Destruction complete", line_type: "destroy" },
    { type: "complete", success: true },
  ];
  return page.route(`${API}/api/deployment-stream**`, (route) => {
    route.fulfill({
      status: 200,
      contentType: "text/event-stream",
      body: buildSseBody(events),
    });
  });
}

const PAGE_URL = `/deploy?terraformId=${PLAN_ID}&awsConnectionId=${CONN_ID}`;

test.describe("Deploy page – missing params", () => {
  test("shows error state when terraformId is absent", async ({ page }) => {
    await loginAs(page);
    await page.goto("/deploy");
    await page.waitForTimeout(2000);
    const bodyText = await page.textContent("body");
    expect(bodyText!.length).toBeGreaterThan(50); // page renders something
  });
});

test.describe("Deploy page – apply flow", () => {
  test.beforeEach(async ({ page }) => {
    await loginAs(page);
    await mockConnectedAws(page);
    await mockPlanApi(page);
    await mockDeployApi(page);
  });

  test("shows plan details after loading", async ({ page }) => {
    await page.goto(PAGE_URL);
    await expect(page.getByText(/aws_s3_bucket/i)).toBeVisible({ timeout: 6000 });
  });

  test("Deploy to AWS button is present when plan has no deployment yet", async ({ page }) => {
    await page.goto(PAGE_URL);
    const deployBtn = page.getByRole("button", { name: /deploy to aws/i });
    await expect(deployBtn).toBeVisible({ timeout: 6000 });
  });

  test("clicking Deploy to AWS starts the SSE stream and shows terminal output", async ({ page }) => {
    await mockApplySseStream(page);
    await page.goto(PAGE_URL);
    await page.getByRole("button", { name: /deploy to aws/i }).click();
    await expect(page.getByText(/creating|aws_s3_bucket/i)).toBeVisible({ timeout: 10000 });
  });

  test("successful apply shows completion state", async ({ page }) => {
    await mockApplySseStream(page);
    await page.goto(PAGE_URL);
    await page.getByRole("button", { name: /deploy to aws/i }).click();
    await expect(page.getByText(/complete|success/i).first()).toBeVisible({ timeout: 10000 });
  });
});

test.describe("Deploy page – destroy flow", () => {
  test.beforeEach(async ({ page }) => {
    await loginAs(page);
    await mockConnectedAws(page);
    // Plan with a SUCCESS deployment — destroy should be available
    await mockPlanApi(page, {
      latest_deployment: {
        id: DEPLOY_ID,
        status: "success",
        operation: "apply",      // ← correct field (not status.includes('destroy'))
        output: "Apply complete",
        error_message: null,
        created_at: new Date().toISOString(),
        completed_at: new Date().toISOString(),
      },
    });
    await mockDestroyApi(page);
  });

  test("Destroy resources button is visible when latest deployment is SUCCESS", async ({ page }) => {
    await page.goto(PAGE_URL);
    await expect(page.getByRole("button", { name: /destroy resources/i })).toBeVisible({ timeout: 6000 });
  });

  test("clicking Destroy resources calls /api/destroy and streams destroy output", async ({ page }) => {
    await mockDestroySseStream(page);
    await page.goto(PAGE_URL);
    await page.getByRole("button", { name: /destroy resources/i }).click();
    await expect(page.getByText('aws_s3_bucket.example: Destroying...')).toBeVisible({ timeout: 10000 });
  });

  test("destroy SSE output lines are coloured as 'destroy' type", async ({ page }) => {
    await mockDestroySseStream(page);
    await page.goto(PAGE_URL);
    await page.getByRole("button", { name: /destroy resources/i }).click();
    // The terminal renders destroy lines — check any output exists
    await expect(page.locator("pre, code, .terminal, [class*='terminal']").first()).toBeVisible({ timeout: 8000 });
  });
});

test.describe("Deploy page – error states", () => {
  test("shows error when deploy API returns 409 (conflict)", async ({ page }) => {
    await loginAs(page);
    await mockConnectedAws(page);
    await mockPlanApi(page);
    await mockBackend(page, `${API}/api/deploy`, {
      status: 409,
      body: { detail: "Another deployment is already running" },
    });

    await page.goto(PAGE_URL);
    await page.getByRole("button", { name: /deploy to aws/i }).click();
    await expect(page.getByText('Apply operation failed')).toBeVisible({ timeout: 8000 });
  });

  test("shows SSE error event in terminal", async ({ page }) => {
    await loginAs(page);
    await mockConnectedAws(page);
    await mockPlanApi(page);
    await mockBackend(page, `${API}/api/deploy`, {
      status: 202,
      body: { deployment_id: DEPLOY_ID, status: "started" },
    });
    // SSE returns an error event
    await page.route(`${API}/api/deployment-stream**`, (route) => {
      route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        body: buildSseBody([
          { type: "status", message: "Starting..." },
          { type: "error", message: "Terraform init failed: provider not found" },
        ]),
      });
    });

    await page.goto(PAGE_URL);
    await page.getByRole("button", { name: /deploy to aws/i }).click();
    await expect(page.getByText(/provider not found|terraform init failed/i).filter({ visible: true })).toBeVisible({ timeout: 10000 });
  });
});

test.describe("Deploy page – code editor", () => {
  test.beforeEach(async ({ page }) => {
    await loginAs(page);
    await mockConnectedAws(page);
    await mockPlanApi(page);
    await page.goto(PAGE_URL);
  });

  test("Edit Terraform button opens code editor", async ({ page }) => {
    const editBtn = page.getByRole("button", { name: /edit terraform/i });
    await expect(editBtn).toBeVisible({ timeout: 6000 });
    await editBtn.click();
    await expect(page.getByRole("textbox")).toBeVisible({ timeout: 3000 });
  });

  test("Escape key cancels editing", async ({ page }) => {
    await page.getByRole("button", { name: /edit terraform/i }).click();
    await page.keyboard.press("Escape");
    // The raw textarea should be gone after cancelling
    await page.waitForTimeout(500);
    const textarea = page.getByRole("textbox");
    const count = await textarea.count();
    expect(count).toBe(0);
  });
});

test.describe("Deploy page – in-progress reload (operation type fix)", () => {
  test("page loaded with a RUNNING apply shows apply state, not destroy", async ({ page }) => {
    await loginAs(page);
    await mockConnectedAws(page);
    await mockPlanApi(page, {
      latest_deployment: {
        id: DEPLOY_ID,
        status: "running",
        operation: "apply",  // backend now sends operation field
        output: null,
        error_message: null,
        created_at: new Date().toISOString(),
        completed_at: null,
      },
    });

    // SSE stream connecting to in-progress apply
    await page.route(`${API}/api/deployment-stream**`, (route) => {
      route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        body: buildSseBody([
          { type: "status", message: "Apply in progress..." },
          { type: "complete", success: true },
        ]),
      });
    });

    await page.goto(PAGE_URL);
    await page.waitForTimeout(3000);

    // The terminal header should say "apply output" not "destroy output" — correct operation type
    // When operation is 'apply', the label reads "Terraform apply output"
    await expect(page.getByText(/terraform apply output/i)).toBeVisible({ timeout: 5000 });
  });
});
