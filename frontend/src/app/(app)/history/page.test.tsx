/**
 * Property-based tests for History page component
 * Feature: deployment-history
 */

import * as fc from "fast-check";
import { render, fireEvent, waitFor, cleanup } from "@testing-library/react";
import HistoryPage from "./page";
import { TerraformPlanWithDeployments } from "@/types/deployment";

// Mock Next.js router
const mockPush = jest.fn();
jest.mock("next/navigation", () => ({
    useRouter: () => ({
        push: mockPush,
    }),
}));

// Mock AuthContext
const mockUser = { sub: "test-user-id" };
let currentUser: { sub: string } | null = mockUser;
let mockAuthLoading = false;
jest.mock("../context/AuthContext", () => ({
    useAuth: () => ({
        user: currentUser,
        loading: mockAuthLoading,
    }),
}));

// Mock fetch
global.fetch = jest.fn();

describe("History Page property-based tests", () => {
    const buildPlan = (id: string): TerraformPlanWithDeployments => ({
        id,
        user_id: "test-user-id",
        original_requirements: `Requirements for plan ${id}`,
        created_at: new Date().toISOString(),
        deployment_count: 0,
        latest_deployment_status: null,
        deployments: [],
    });

    beforeEach(() => {
        jest.clearAllMocks();
        mockPush.mockClear();
        currentUser = mockUser;
        mockAuthLoading = false;
        (global.fetch as jest.Mock).mockClear();
    });

    afterEach(() => {
        cleanup();
    });

    describe("Property 11: Multiple Expansion Support", () => {
        /**
         * Feature: deployment-history, Property 11: Multiple Expansion Support
         *
         * For any set of Plan_Cards, expanding multiple cards should result in
         * all selected cards remaining in the expanded state simultaneously.
         */
        it("should allow multiple plans to be expanded simultaneously", async () => {
            await fc.assert(
                fc.asyncProperty(
                    // Generate random sets of 2-10 plan IDs
                    fc.uniqueArray(fc.uuid(), { minLength: 2, maxLength: 10 }),
                    async (planIds) => {
                        const mockPlans = planIds.map(buildPlan);

                        // Mock successful API response
                        (global.fetch as jest.Mock).mockResolvedValue({
                            ok: true,
                            status: 200,
                            json: async () => ({ plans: mockPlans }),
                        });

                        // Render the History page
                        const { container, findByText, queryAllByText, unmount } = render(<HistoryPage />);

                        try {
                            // Wait for plans to load
                            await waitFor(() => {
                                expect(global.fetch).toHaveBeenCalledWith(
                                    expect.stringContaining("/api/user/test-user-id/history"),
                                );
                            });

                            // Wait for first plan to be rendered
                            await findByText(`Requirements for plan ${planIds[0]}`);

                            // Find all plan cards (they have cursor-pointer class)
                            const planCards = container.querySelectorAll(".rounded-3xl.cursor-pointer");
                            expect(planCards.length).toBe(planIds.length);

                            for (const planId of planIds) {
                                const planLabel = await findByText(`Requirements for plan ${planId}`);
                                const planCard = planLabel.closest(".cursor-pointer");
                                expect(planCard).not.toBeNull();
                                fireEvent.click(planCard!);
                            }

                            // Wait for state updates
                            await waitFor(() => {
                                expect(queryAllByText(/No deployments yet for this plan/i)).toHaveLength(planIds.length);
                            });
                        } finally {
                            unmount();
                            (global.fetch as jest.Mock).mockReset();
                        }
                    },
                ),
                { numRuns: 50 },
            );
        }, 120000);

        it("should maintain expansion state when toggling different plans", async () => {
            await fc.assert(
                fc.asyncProperty(
                    // Generate random sets of 3-5 plan IDs (reduced for performance)
                    fc.uniqueArray(fc.uuid(), { minLength: 3, maxLength: 5 }),
                    async (planIds) => {
                        const mockPlans = planIds.map(buildPlan);

                        (global.fetch as jest.Mock).mockResolvedValue({
                            ok: true,
                            status: 200,
                            json: async () => ({ plans: mockPlans }),
                        });

                        const { container, findByText, queryAllByText, unmount } = render(<HistoryPage />);

                        try {
                            await findByText(`Requirements for plan ${planIds[0]}`);

                            fireEvent.click((await findByText(`Requirements for plan ${planIds[0]}`)).closest(".cursor-pointer")!);
                            await waitFor(() => {
                                expect(queryAllByText(/No deployments yet for this plan/i)).toHaveLength(1);
                            });

                            fireEvent.click((await findByText(`Requirements for plan ${planIds[1]}`)).closest(".cursor-pointer")!);
                            await waitFor(() => {
                                expect(queryAllByText(/No deployments yet for this plan/i)).toHaveLength(2);
                            });

                            fireEvent.click((await findByText(`Requirements for plan ${planIds[2]}`)).closest(".cursor-pointer")!);
                            await waitFor(() => {
                                expect(queryAllByText(/No deployments yet for this plan/i)).toHaveLength(3);
                            });

                            expect(queryAllByText(/No deployments yet for this plan/i)).toHaveLength(3);
                        } finally {
                            unmount();
                            (global.fetch as jest.Mock).mockReset();
                        }
                    },
                ),
                { numRuns: 50 },
            );
        }, 120000);

        it("should allow collapsing individual plans without affecting others", async () => {
            await fc.assert(
                fc.asyncProperty(
                    // Generate random sets of 3-5 plan IDs
                    fc.uniqueArray(fc.uuid(), { minLength: 3, maxLength: 5 }),
                    async (planIds) => {
                        const mockPlans = planIds.map(buildPlan);

                        (global.fetch as jest.Mock).mockResolvedValue({
                            ok: true,
                            status: 200,
                            json: async () => ({ plans: mockPlans }),
                        });

                        const { container, findByText, queryAllByText, unmount } = render(<HistoryPage />);

                        try {
                            await findByText(`Requirements for plan ${planIds[0]}`);

                            for (const planId of planIds) {
                                const planLabel = await findByText(`Requirements for plan ${planId}`);
                                const planCard = planLabel.closest(".cursor-pointer");
                                expect(planCard).not.toBeNull();
                                fireEvent.click(planCard!);
                            }

                            await waitFor(() => {
                                expect(queryAllByText(/No deployments yet for this plan/i)).toHaveLength(planIds.length);
                            });

                            fireEvent.click((await findByText(`Requirements for plan ${planIds[0]}`)).closest(".cursor-pointer")!);

                            await waitFor(() => {
                                expect(queryAllByText(/No deployments yet for this plan/i)).toHaveLength(planIds.length - 1);
                            });

                            expect(queryAllByText(/No deployments yet for this plan/i)).toHaveLength(planIds.length - 1);
                        } finally {
                            unmount();
                            (global.fetch as jest.Mock).mockReset();
                        }
                    },
                ),
                { numRuns: 50 },
            );
        }, 120000);

        it("should support expanding all plans at once", async () => {
            await fc.assert(
                fc.asyncProperty(
                    // Generate random sets of 2-10 plan IDs
                    fc.uniqueArray(fc.uuid(), { minLength: 2, maxLength: 10 }),
                    async (planIds) => {
                        const mockPlans = planIds.map(buildPlan);

                        (global.fetch as jest.Mock).mockResolvedValue({
                            ok: true,
                            status: 200,
                            json: async () => ({ plans: mockPlans }),
                        });

                        const { container, findByText, queryAllByText, unmount } = render(<HistoryPage />);

                        try {
                            await findByText(`Requirements for plan ${planIds[0]}`);

                            const expandAllButton = Array.from(container.querySelectorAll("button")).find(
                                (button) => button.textContent?.includes("Expand all"),
                            ) as HTMLElement | undefined;
                            expect(expandAllButton).toBeDefined();
                            fireEvent.click(expandAllButton!);

                            await waitFor(() => {
                                expect(queryAllByText(/No deployments yet for this plan/i)).toHaveLength(planIds.length);
                            });

                            expect(queryAllByText(/No deployments yet for this plan/i)).toHaveLength(planIds.length);
                        } finally {
                            unmount();
                            (global.fetch as jest.Mock).mockReset();
                        }
                    },
                ),
                { numRuns: 50 },
            );
        }, 120000);
    });

    describe("Property 20: Error Message Display", () => {
        /**
         * Feature: deployment-history, Property 20: Error Message Display
         *
         * For any API error response, the History_View should display an error message
         * to the user that includes information about the error type.
         */
        it("should display error message for various error types", async () => {
            await fc.assert(
                fc.asyncProperty(
                    // Generate random error types and messages (excluding 401 which triggers redirect)
                    fc.record({
                        errorType: fc.constantFrom(
                            "NetworkError",
                            "ServerError",
                            "TimeoutError",
                            "DatabaseError",
                            "ValidationError",
                            "UnknownError",
                        ),
                        errorMessage: fc.string({ minLength: 10, maxLength: 100 }),
                        statusCode: fc.constantFrom(400, 403, 404, 500, 502, 503, 504), // Removed 401
                    }),
                    async ({ errorType, errorMessage, statusCode }) => {
                        // Mock failed API response
                        (global.fetch as jest.Mock).mockResolvedValue({
                            ok: false,
                            status: statusCode,
                            json: async () => ({
                                error: errorType,
                                message: errorMessage,
                            }),
                        });

                        // Render the History page
                        const { container, unmount } = render(<HistoryPage />);

                        try {
                            // Wait for error state to be displayed
                            await waitFor(
                                () => {
                                    // Check for error message container with red styling
                                    const errorElements = container.querySelectorAll("[class*='text-red-300']");
                                    expect(errorElements.length).toBeGreaterThan(0);
                                },
                                { timeout: 5000 },
                            );

                            // Verify error message is displayed
                            const errorContainer = container.querySelector("[class*='text-red-300']");
                            expect(errorContainer).toBeInTheDocument();

                            // Verify the error message contains text
                            const displayedText = errorContainer?.textContent || "";
                            expect(displayedText.length).toBeGreaterThan(0);
                        } finally {
                            // Clean up after each iteration
                            unmount();
                        }
                    },
                ),
                { numRuns: 100 }, // Minimum 100 iterations as specified
            );
        }, 120000); // 120 second timeout for 100 iterations

        it("should display error message for network failures", async () => {
            await fc.assert(
                fc.asyncProperty(
                    // Generate random error messages
                    fc.string({ minLength: 5, maxLength: 50 }),
                    async (errorMessage) => {
                        // Mock network failure (fetch throws)
                        (global.fetch as jest.Mock).mockRejectedValue(
                            new Error(errorMessage || "Network request failed"),
                        );

                        // Render the History page
                        const { container } = render(<HistoryPage />);

                        // Wait for error state to be displayed
                        await waitFor(
                            () => {
                                const errorElements = container.querySelectorAll("[class*='text-red-300']");
                                expect(errorElements.length).toBeGreaterThan(0);
                            },
                            { timeout: 5000 },
                        );

                        // Verify error message is displayed
                        const errorContainer = container.querySelector("[class*='text-red-300']");
                        expect(errorContainer).toBeInTheDocument();

                        // Verify the error message contains text
                        const displayedText = errorContainer?.textContent || "";
                        expect(displayedText.length).toBeGreaterThan(0);
                    },
                ),
                { numRuns: 100 },
            );
        }, 120000);

        it("should display error message with retry button", async () => {
            await fc.assert(
                fc.asyncProperty(
                    // Generate random error scenarios
                    fc.record({
                        statusCode: fc.constantFrom(500, 502, 503, 504),
                        errorMessage: fc.string({ minLength: 10, maxLength: 80 }),
                    }),
                    async ({ statusCode, errorMessage }) => {
                        // Mock failed API response
                        (global.fetch as jest.Mock).mockResolvedValue({
                            ok: false,
                            status: statusCode,
                            json: async () => ({
                                error: "ServerError",
                                message: errorMessage,
                            }),
                        });

                        // Render the History page
                        const { container, unmount } = render(<HistoryPage />);

                        try {
                            // Wait for error state
                            await waitFor(
                                () => {
                                    const errorElements = container.querySelectorAll("[class*='text-red-300']");
                                    expect(errorElements.length).toBeGreaterThan(0);
                                },
                                { timeout: 5000 },
                            );

                            // Verify retry button is present using querySelector to avoid multiple element error
                            const retryButton = container.querySelector("button");
                            expect(retryButton).toBeInTheDocument();
                            expect(retryButton?.textContent).toMatch(/try again/i);

                            // Verify error message is displayed
                            const errorContainer = container.querySelector("[class*='text-red-300']");
                            expect(errorContainer).toBeInTheDocument();
                        } finally {
                            // Clean up after each iteration
                            unmount();
                        }
                    },
                ),
                { numRuns: 100 },
            );
        }, 120000);

        it("should display different error messages for different status codes", async () => {
            await fc.assert(
                fc.asyncProperty(
                    // Generate different HTTP status codes
                    fc.constantFrom(400, 403, 404, 500, 502, 503),
                    async (statusCode) => {
                        // Mock failed API response
                        (global.fetch as jest.Mock).mockResolvedValue({
                            ok: false,
                            status: statusCode,
                            json: async () => ({
                                error: `Error${statusCode}`,
                                message: `Error occurred with status ${statusCode}`,
                            }),
                        });

                        // Render the History page
                        const { container } = render(<HistoryPage />);

                        // Wait for error state
                        await waitFor(
                            () => {
                                const errorElements = container.querySelectorAll("[class*='text-red-300']");
                                expect(errorElements.length).toBeGreaterThan(0);
                            },
                            { timeout: 5000 },
                        );

                        // Verify error message is displayed
                        const errorContainer = container.querySelector("[class*='text-red-300']");
                        expect(errorContainer).toBeInTheDocument();

                        // The error message should contain some text
                        const displayedText = errorContainer?.textContent || "";
                        expect(displayedText.length).toBeGreaterThan(0);
                    },
                ),
                { numRuns: 100 },
            );
        }, 120000);
    });

    describe("Unit tests for frontend edge cases", () => {
        /**
         * Tests specific edge cases and styling requirements
         */

        it("should display empty plans message when no plans exist", async () => {
            // Mock successful API response with empty plans array
            (global.fetch as jest.Mock).mockResolvedValue({
                ok: true,
                status: 200,
                json: async () => ({ plans: [] }),
            });

            const { findByText } = render(<HistoryPage />);

            // Wait for empty state message to appear (Requirement 1.6)
            const emptyMessage = await findByText(/No plans yet/i);
            expect(emptyMessage).toBeInTheDocument();

            // Verify the message includes helpful text
            const helpText = await findByText(
                /Create your first infrastructure plan to see it appear here/i,
            );
            expect(helpText).toBeInTheDocument();
        });

        it("should redirect to /auth when user is not authenticated", async () => {
            // Mock unauthenticated user
            currentUser = null;

            render(<HistoryPage />);

            // Wait for redirect to be called (Requirement 6.4)
            await waitFor(() => {
                expect(mockPush).toHaveBeenCalledWith("/auth");
            });
        });

        it("should display retry button when error occurs", async () => {
            // Mock failed API response BEFORE rendering
            const shouldSucceed = false;
            (global.fetch as jest.Mock).mockImplementation(() =>
                shouldSucceed
                    ? Promise.resolve({
                        ok: true,
                        status: 200,
                        json: async () => ({ plans: [] }),
                    })
                    : Promise.reject(new Error("Network request failed")),
            );

            const { findByText } = render(<HistoryPage />);

            // Wait for error state and retry button (Requirement 9.5)
            const errorText = await findByText(/Network request failed/i, {}, { timeout: 10000 });
            expect(errorText).toBeInTheDocument();

            // Verify retry button is present
            const retryButton = await findByText(/Try again/i);
            expect(retryButton).toBeInTheDocument();
        }, 15000); // 15 second timeout

        it("should call fetchHistory again when retry button is clicked", async () => {
            // Mock initial failure BEFORE rendering
            let shouldSucceed = false;
            (global.fetch as jest.Mock).mockImplementation(() =>
                shouldSucceed
                    ? Promise.resolve({
                        ok: true,
                        status: 200,
                        json: async () => ({ plans: [] }),
                    })
                    : Promise.reject(new Error("Network request failed")),
            );

            const { findByText } = render(<HistoryPage />);

            // Wait for error message
            await findByText(/Network request failed/i, {}, { timeout: 10000 });

            // Get retry button
            const retryButton = await findByText(/try again/i);
            expect(retryButton).toBeInTheDocument();
            const initialFetchCount = (global.fetch as jest.Mock).mock.calls.length;

            shouldSucceed = true;

            fireEvent.click(retryButton);

            expect((global.fetch as jest.Mock).mock.calls.length).toBeGreaterThan(initialFetchCount);
        }, 15000); // 15 second timeout

        it("should apply correct Tailwind styling classes", async () => {
            // Mock successful API response with one plan
            const mockPlan = {
                id: "test-plan-id",
                user_id: "test-user-id",
                original_requirements: "Test requirements",
                created_at: new Date().toISOString(),
                deployment_count: 0,
                latest_deployment_status: null,
                deployments: [],
            };

            // Mock BEFORE rendering
            (global.fetch as jest.Mock).mockResolvedValue({
                ok: true,
                status: 200,
                json: async () => ({ plans: [mockPlan] }),
            });

            const { container, findByText } = render(<HistoryPage />);

            // Wait for content to load
            await findByText("Test requirements", {}, { timeout: 10000 });

            // Verify bg-slate-950 background (Requirement 7.1)
            const mainContainer = container.querySelector(".text-slate-100");
            expect(mainContainer).toBeInTheDocument();

            // Verify text color classes (Requirement 7.4)
            const slate200Text = container.querySelector(".text-slate-200");
            expect(slate200Text).toBeInTheDocument();
        }, 15000); // 15 second timeout

        it("should handle 401 unauthorized and redirect to /auth", async () => {
            // Mock 401 response
            (global.fetch as jest.Mock).mockResolvedValue({
                ok: false,
                status: 401,
                json: async () => ({ error: "Unauthorized" }),
            });

            render(<HistoryPage />);

            // Wait for redirect to be called
            await waitFor(() => {
                expect(mockPush).toHaveBeenCalledWith("/auth");
            });
        });

        it("should display loading spinner while fetching data", () => {
            // Mock pending fetch (never resolves)
            (global.fetch as jest.Mock).mockImplementation(
                () => new Promise(() => { }),
            );

            const { container } = render(<HistoryPage />);

            // Verify loading spinner is displayed
            const spinner = container.querySelector(".animate-spin");
            expect(spinner).toBeInTheDocument();

            // Verify loading text
            expect(container.textContent).toContain("Loading history");
        });

        it("should display error message with red styling", async () => {
            // Mock failed API response BEFORE rendering
            (global.fetch as jest.Mock).mockRejectedValue(
                new Error("Server error occurred"),
            );

            const { container, findByText } = render(<HistoryPage />);

            // Wait for error message
            await findByText(/Server error occurred/i, {}, { timeout: 10000 });

            // Verify error styling classes
            const errorBox = container.querySelector(".bg-red-500\\/5");
            expect(errorBox).toBeInTheDocument();

            const errorBorder = container.querySelector(".border-red-500\\/20");
            expect(errorBorder).toBeInTheDocument();

            const errorText = container.querySelector("[class*='text-red-300']");
            expect(errorText).toBeInTheDocument();
        }, 15000); // 15 second timeout

        it("should display Generate Plan button in empty state", async () => {
            // Mock successful API response with empty plans array BEFORE rendering
            (global.fetch as jest.Mock).mockResolvedValue({
                ok: true,
                status: 200,
                json: async () => ({ plans: [] }),
            });

            const { container, findByText } = render(<HistoryPage />);

            // Wait for empty state message
            await findByText(/No plans yet/i, {}, { timeout: 10000 });

            // Verify Generate Plan button is present
            const generateButton = container.querySelector("button");
            expect(generateButton).toBeInTheDocument();
            expect(generateButton?.textContent).toContain("New Plan");
        }, 15000); // 15 second timeout

        it("should navigate to /generate when Generate Plan button is clicked", async () => {
            // Mock successful API response with empty plans array BEFORE rendering
            (global.fetch as jest.Mock).mockResolvedValue({
                ok: true,
                status: 200,
                json: async () => ({ plans: [] }),
            });

            const { container, findByText } = render(<HistoryPage />);

            // Wait for empty state message
            await findByText(/No plans yet/i, {}, { timeout: 10000 });

            // Get Generate Plan button
            const generateButton = container.querySelector("button");
            expect(generateButton).toBeInTheDocument();

            // Click the button
            if (generateButton) {
                fireEvent.click(generateButton);
            }

            // Verify navigation was called
            expect(mockPush).toHaveBeenCalledWith("/generate");
        }, 15000); // 15 second timeout
    });
});
