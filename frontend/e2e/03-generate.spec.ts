/**
 * Generate page tests
 *
 * Checks:
 * - Page renders textarea and example prompts
 * - Clicking an example pre-fills the textarea
 * - Generate button is visible
 * - Successful generation shows "Continue to deploy" button that navigates to /preview?terraformId=<id>
 * - API error during generation shows an error message
 * - Validation errors from the backend are surfaced on the generate page
 * - While generating the button shows a loading state
 */

import { test, expect } from "@playwright/test";
import { loginAs, mockBackend, mockConnectedAws, FAKE_USER, API } from "./helpers";

const GENERATE_ENDPOINT = `${API}/api/structure-requirements`;

test.describe("Generate page", () => {
  test.beforeEach(async ({ page }) => {
    await loginAs(page);
    await mockConnectedAws(page);
    await page.goto("/generate");
  });

  test("renders textarea and example prompts", async ({ page }) => {
    await expect(page.getByRole("textbox")).toBeVisible({ timeout: 5000 });
    // At least one example button should be visible
    await expect(page.getByRole("button", { name: /simple web app|static website|postgres/i }).first()).toBeVisible();
  });

  test("clicking an example fills the textarea", async ({ page }) => {
    const exampleBtn = page.getByRole("button", { name: /simple web app on ec2/i });
    await exampleBtn.click();
    const textarea = page.getByRole("textbox");
    const value = await textarea.inputValue();
    expect(value.length).toBeGreaterThan(20);
  });

  test("Generate Terraform button is visible", async ({ page }) => {
    const generateBtn = page.getByRole("button", { name: /generate terraform/i });
    await expect(generateBtn).toBeVisible({ timeout: 5000 });
  });

  test("successful generation shows Continue to deploy button and navigates to /preview", async ({ page }) => {
    await mockBackend(page, GENERATE_ENDPOINT, {
      status: 200,
      body: {
        status: "success",
        terraform_id: "plan-new-123",
        validation: { valid: true, errors: null },
        message: "Terraform generated successfully",
      },
    });

    const textarea = page.getByRole("textbox");
    await textarea.fill("Create an S3 bucket named my-test-bucket");
    await page.getByRole("button", { name: /generate terraform/i }).click();

    // After generation, "Continue to deploy" button appears
    const continueBtn = await page.waitForSelector('button:has-text("Continue to deploy")', {
      timeout: 10000,
    });
    await continueBtn.click();

    await page.waitForURL("**/preview**", { timeout: 8000 });
    expect(page.url()).toContain("terraformId=plan-new-123");
  });

  test("shows error message when generation fails", async ({ page }) => {
    await mockBackend(page, GENERATE_ENDPOINT, {
      status: 500,
      body: { detail: "Bedrock service unavailable" },
    });

    const textarea = page.getByRole("textbox");
    await textarea.fill("Create an EC2 instance");
    await page.getByRole("button", { name: /generate terraform/i }).click();

    await expect(page.getByText(/error|failed|unavailable/i).first()).toBeVisible({ timeout: 8000 });
    // Should stay on /generate
    await expect(page).toHaveURL(/\/generate/);
  });

  test("shows validation errors when generated Terraform is invalid", async ({ page }) => {
    await mockBackend(page, GENERATE_ENDPOINT, {
      status: 200,
      body: {
        status: "error",
        terraform_id: "plan-invalid-456",
        validation: {
          valid: false,
          errors: 'Error: An argument named "invalid_arg" is not expected here.',
        },
        message: "Generated with validation errors",
      },
    });

    await page.getByRole("textbox").fill("Build something ambiguous");
    await page.getByRole("button", { name: /generate terraform/i }).click();

    // Stays on /generate and shows validation error
    await expect(page.getByText(/invalid_arg|validation|error/i).first()).toBeVisible({ timeout: 8000 });
    await expect(page).toHaveURL(/\/generate/);
  });

  test("Generate button shows loading indicator while request is in-flight", async ({ page }) => {
    // Use a delayed response to observe the loading state
    await page.route(GENERATE_ENDPOINT, async (route) => {
      await new Promise((r) => setTimeout(r, 1500));
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          status: "success",
          terraform_id: "plan-slow-789",
          validation: { valid: true },
        }),
      });
    });

    await page.getByRole("textbox").fill("Deploy something slowly");
    await page.getByRole("button", { name: /generate terraform/i }).click();

    // During the delay the button should be disabled/loading
    const generateBtn = page.getByRole("button", { name: /generating|generate terraform/i }).first();
    await expect(generateBtn).toBeDisabled();
  });

  test("navigation links in header work", async ({ page }) => {
    await expect(page.getByRole("link", { name: /history/i })).toBeVisible();
    await page.getByRole("link", { name: /history/i }).click();
    await page.waitForURL("**/history**", { timeout: 5000 });
    await expect(page).toHaveURL(/\/history/);
  });
});
