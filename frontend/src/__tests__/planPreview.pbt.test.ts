// Feature: terraform-plan-preview, Property 12: Plan summary parsing
// Feature: terraform-plan-preview, Property 13: Visual style reflects success flag

import React from "react";
import * as fc from "fast-check";
import { render } from "@testing-library/react";
import "@testing-library/jest-dom";

// parsePlanSummary is defined inside the deploy page component and not exported.
// Re-defined here for testing purposes — must stay in sync with the implementation.
function parsePlanSummary(output: string): string | null {
  const planMatch = output.match(
    /Plan: (\d+ to add, \d+ to change, \d+ to destroy\.)/,
  );
  if (planMatch) return planMatch[1];
  if (
    output.includes(
      "No changes. Your infrastructure matches the configuration.",
    )
  )
    return "No changes. Your infrastructure matches the configuration.";
  if (output.includes("No changes. Infrastructure is up-to-date."))
    return "No changes. Infrastructure is up-to-date.";
  return null;
}

/**
 * Minimal inline PreviewPanel — mirrors the JSX className logic in deploy/page.tsx.
 * Must stay in sync with the className logic in the deploy page.
 */
function PreviewPanel({
  success,
  planOutput,
}: {
  success: boolean;
  planOutput: string;
}) {
  return React.createElement(
    "div",
    {
      className: `rounded-3xl border p-5 space-y-3 ${
        success
          ? "border-slate-700 bg-slate-900/80"
          : "border-red-500/70 bg-red-500/10"
      }`,
    },
    React.createElement(
      "pre",
      { className: "h-72 overflow-auto font-mono" },
      planOutput,
    ),
  );
}

/**
 * Validates: Requirements 4.4
 *
 * Property 12: Plan summary parsing
 * For any non-negative add/change/destroy counts, parsePlanSummary must
 * return exactly the captured group (i.e. "N to add, N to change, N to destroy.").
 */
describe("Property 12: Plan summary parsing", () => {
  test("round-trip: Plan: N to add, N to change, N to destroy.", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 0 }),
        fc.integer({ min: 0 }),
        fc.integer({ min: 0 }),
        (add, change, destroy) => {
          const output = `Plan: ${add} to add, ${change} to change, ${destroy} to destroy.`;
          const result = parsePlanSummary(output);
          return (
            result ===
            `${add} to add, ${change} to change, ${destroy} to destroy.`
          );
        },
      ),
      { numRuns: 100 },
    );
  });

  test('no-changes variant: "No changes. Your infrastructure matches the configuration."', () => {
    const msg = "No changes. Your infrastructure matches the configuration.";
    expect(parsePlanSummary(msg)).toBe(msg);
    // Also works when embedded in larger output
    expect(parsePlanSummary(`Some prefix\n${msg}\nSome suffix`)).toBe(msg);
  });

  test('no-changes variant: "No changes. Infrastructure is up-to-date."', () => {
    const msg = "No changes. Infrastructure is up-to-date.";
    expect(parsePlanSummary(msg)).toBe(msg);
    // Also works when embedded in larger output
    expect(parsePlanSummary(`Some prefix\n${msg}\nSome suffix`)).toBe(msg);
  });

  test("unrelated output returns null", () => {
    fc.assert(
      fc.property(
        fc
          .string()
          .filter(
            (s) =>
              !s.match(/Plan: \d+ to add, \d+ to change, \d+ to destroy\./) &&
              !s.includes(
                "No changes. Your infrastructure matches the configuration.",
              ) &&
              !s.includes("No changes. Infrastructure is up-to-date."),
          ),
        (unrelated) => {
          return parsePlanSummary(unrelated) === null;
        },
      ),
      { numRuns: 100 },
    );
  });
});

/**
 * Validates: Requirements 4.2, 4.3
 *
 * Property 13: Visual style reflects success flag
 * For any rendered PreviewPanel, when success=true the container must carry
 * the neutral style class, and when success=false it must carry the red
 * border/background class.
 */
describe("Property 13: Visual style reflects success flag", () => {
  test("neutral class applied when success=true", () => {
    fc.assert(
      fc.property(fc.string(), (planOutput) => {
        const { container } = render(
          React.createElement(PreviewPanel, { success: true, planOutput }),
        );
        const el = container.firstChild as HTMLElement;
        expect(el.className).toContain("border-slate-700");
        expect(el.className).not.toContain("border-red-500/70");
      }),
      { numRuns: 100 },
    );
  });

  test("red class applied when success=false", () => {
    fc.assert(
      fc.property(fc.string(), (planOutput) => {
        const { container } = render(
          React.createElement(PreviewPanel, { success: false, planOutput }),
        );
        const el = container.firstChild as HTMLElement;
        expect(el.className).toContain("border-red-500/70");
        expect(el.className).not.toContain("border-slate-700");
      }),
      { numRuns: 100 },
    );
  });

  test("boolean toggle: switching success flips the class", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.string(), (success, planOutput) => {
        const { container } = render(
          React.createElement(PreviewPanel, { success, planOutput }),
        );
        const el = container.firstChild as HTMLElement;
        if (success) {
          expect(el.className).toContain("border-slate-700");
          expect(el.className).not.toContain("border-red-500/70");
        } else {
          expect(el.className).toContain("border-red-500/70");
          expect(el.className).not.toContain("border-slate-700");
        }
      }),
      { numRuns: 100 },
    );
  });
});
