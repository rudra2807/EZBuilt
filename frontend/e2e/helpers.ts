/**
 * Shared helpers for EZBuilt Playwright tests.
 *
 * All authenticated tests call `loginAs()` which installs a fake id_token
 * cookie so the /api/auth/me handler returns a real user object — no Cognito
 * round-trip required.
 */

import { Page, Route } from "@playwright/test";

// ────────────────────────────────────────────────────────────────────────────
// Fake user / JWT
// ────────────────────────────────────────────────────────────────────────────

export const FAKE_USER = {
  sub: "test-user-id-123",
  email: "test@example.com",
  name: "Test User",
};

/** Build a minimal (unsigned) id_token JWT containing the fake user payload. */
function fakeIdToken(): string {
  const header = Buffer.from(JSON.stringify({ alg: "RS256", typ: "JWT" })).toString("base64url");
  const payload = Buffer.from(JSON.stringify(FAKE_USER)).toString("base64url");
  return `${header}.${payload}.fakesignature`;
}

/** Inject the fake id_token cookie so /api/auth/me decodes it as FAKE_USER. */
export async function loginAs(page: Page): Promise<void> {
  await page.context().addCookies([
    {
      name: "id_token",
      value: fakeIdToken(),
      domain: "localhost",
      path: "/",
      httpOnly: true,
      secure: false,
    },
  ]);
}

// ────────────────────────────────────────────────────────────────────────────
// Backend API mocks
// ────────────────────────────────────────────────────────────────────────────

export const API = "http://localhost:8000";

type MockOptions = {
  status?: number;
  body?: unknown;
};

/** Mock a specific backend URL with a JSON response.
 *  String patterns automatically get "**" appended so query-param requests match. */
export async function mockBackend(
  page: Page,
  urlPattern: string | RegExp,
  opts: MockOptions = {}
): Promise<void> {
  // Playwright string patterns are glob-matched exactly — add ** so URLs with
  // query params (e.g. ?user_id=...) are also intercepted.
  const pattern =
    typeof urlPattern === "string" && !urlPattern.includes("*")
      ? `${urlPattern}**`
      : urlPattern;
  await page.route(pattern, (route: Route) => {
    route.fulfill({
      status: opts.status ?? 200,
      contentType: "application/json",
      body: JSON.stringify(opts.body ?? {}),
    });
  });
}

/** Mock the "no AWS connections" scenario. */
export async function mockNoAwsConnections(page: Page): Promise<void> {
  await mockBackend(page, `${API}/api/user/${FAKE_USER.sub}/aws-connections`, {
    body: { connections: [] },
  });
}

/** Mock a connected AWS integration. */
export async function mockConnectedAws(
  page: Page,
  connectionId = "conn-123"
): Promise<void> {
  await mockBackend(page, `${API}/api/user/${FAKE_USER.sub}/aws-connections`, {
    body: {
      connections: [
        {
          id: connectionId,
          status: "connected",
          role_arn: "arn:aws:iam::123456789012:role/EZBuiltRole",
          aws_account_id: "123456789012",
        },
      ],
    },
  });
}

/** Mock a successful terraform plan. */
export function fakeTerraformPlan(id = "plan-abc") {
  return {
    terraformId: id,
    user_id: FAKE_USER.sub,
    requirements: "Create an S3 bucket",
    terraformCode: 'resource "aws_s3_bucket" "example" { bucket = "my-bucket" }',
    terraform_files: {
      "main.tf": 'resource "aws_s3_bucket" "example" { bucket = "my-bucket" }',
    },
    s3_prefix: `${FAKE_USER.sub}/${id}/v1/`,
    validation: { valid: true, errors: null },
    status: "generated",
    created_at: new Date().toISOString(),
    latest_deployment: null,
  };
}

/** Emit a sequence of SSE events then close the stream. */
export function buildSseBody(events: object[]): string {
  return events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join("");
}
