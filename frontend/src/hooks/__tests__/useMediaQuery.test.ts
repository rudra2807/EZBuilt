/**
 * Tests for useMediaQuery hook
 *
 * Comprehensive test suite covering:
 * - Basic media query matching
 * - Dynamic query changes
 * - Convenience hooks (mobile, tablet, desktop)
 * - Event listener cleanup
 */

import { renderHook, act } from "@testing-library/react";
import {
  useMediaQuery,
  useIsMobile,
  useIsTablet,
  useIsDesktop,
} from "../useMediaQuery";

// Mock matchMedia
const createMatchMediaMock = (matches: boolean) => {
  const listeners: Array<(e: MediaQueryListEvent) => void> = [];

  return {
    matches,
    media: "",
    onchange: null,
    addListener: jest.fn(), // Deprecated
    removeListener: jest.fn(), // Deprecated
    addEventListener: jest.fn(
      (event: string, listener: (e: MediaQueryListEvent) => void) => {
        if (event === "change") {
          listeners.push(listener);
        }
      },
    ),
    removeEventListener: jest.fn(
      (event: string, listener: (e: MediaQueryListEvent) => void) => {
        if (event === "change") {
          const index = listeners.indexOf(listener);
          if (index > -1) {
            listeners.splice(index, 1);
          }
        }
      },
    ),
    dispatchEvent: jest.fn(),
    // Helper to trigger change event
    triggerChange: (newMatches: boolean) => {
      listeners.forEach((listener) => {
        listener({ matches: newMatches, media: "" } as MediaQueryListEvent);
      });
    },
    listeners,
  };
};

describe("useMediaQuery", () => {
  let matchMediaMock: ReturnType<typeof createMatchMediaMock>;

  beforeEach(() => {
    matchMediaMock = createMatchMediaMock(false);
    window.matchMedia = jest.fn(() => matchMediaMock as any);
  });

  afterEach(() => {
    jest.clearAllMocks();
  });

  describe("Basic Functionality", () => {
    it("should return initial match state", () => {
      matchMediaMock = createMatchMediaMock(true);
      window.matchMedia = jest.fn(() => matchMediaMock as any);

      const { result } = renderHook(() => useMediaQuery("(min-width: 768px)"));

      expect(result.current).toBe(true);
    });

    it("should return false when query does not match", () => {
      matchMediaMock = createMatchMediaMock(false);
      window.matchMedia = jest.fn(() => matchMediaMock as any);

      const { result } = renderHook(() => useMediaQuery("(min-width: 768px)"));

      expect(result.current).toBe(false);
    });

    it("should call matchMedia with correct query", () => {
      const query = "(min-width: 1024px)";
      renderHook(() => useMediaQuery(query));

      expect(window.matchMedia).toHaveBeenCalledWith(query);
    });
  });

  describe("Dynamic Updates", () => {
    it("should update when media query match changes", () => {
      matchMediaMock = createMatchMediaMock(false);
      window.matchMedia = jest.fn(() => matchMediaMock as any);

      const { result } = renderHook(() => useMediaQuery("(min-width: 768px)"));

      expect(result.current).toBe(false);

      act(() => {
        matchMediaMock.triggerChange(true);
      });

      expect(result.current).toBe(true);
    });

    it("should update multiple times", () => {
      matchMediaMock = createMatchMediaMock(false);
      window.matchMedia = jest.fn(() => matchMediaMock as any);

      const { result } = renderHook(() => useMediaQuery("(min-width: 768px)"));

      expect(result.current).toBe(false);

      act(() => {
        matchMediaMock.triggerChange(true);
      });
      expect(result.current).toBe(true);

      act(() => {
        matchMediaMock.triggerChange(false);
      });
      expect(result.current).toBe(false);

      act(() => {
        matchMediaMock.triggerChange(true);
      });
      expect(result.current).toBe(true);
    });
  });

  describe("Query Changes", () => {
    it("should update when query prop changes", () => {
      const { result, rerender } = renderHook(
        ({ query }) => useMediaQuery(query),
        { initialProps: { query: "(min-width: 768px)" } },
      );

      expect(window.matchMedia).toHaveBeenCalledWith("(min-width: 768px)");

      rerender({ query: "(min-width: 1024px)" });

      expect(window.matchMedia).toHaveBeenCalledWith("(min-width: 1024px)");
    });

    it("should cleanup old listener when query changes", () => {
      const { rerender } = renderHook(({ query }) => useMediaQuery(query), {
        initialProps: { query: "(min-width: 768px)" },
      });

      expect(matchMediaMock.addEventListener).toHaveBeenCalledTimes(1);

      rerender({ query: "(min-width: 1024px)" });

      expect(matchMediaMock.removeEventListener).toHaveBeenCalledTimes(1);
    });
  });

  describe("Cleanup", () => {
    it("should remove event listener on unmount", () => {
      const { unmount } = renderHook(() => useMediaQuery("(min-width: 768px)"));

      expect(matchMediaMock.addEventListener).toHaveBeenCalledTimes(1);

      unmount();

      expect(matchMediaMock.removeEventListener).toHaveBeenCalledTimes(1);
    });

    it("should not update state after unmount", () => {
      matchMediaMock = createMatchMediaMock(false);
      window.matchMedia = jest.fn(() => matchMediaMock as any);

      const { result, unmount } = renderHook(() =>
        useMediaQuery("(min-width: 768px)"),
      );

      expect(result.current).toBe(false);

      unmount();

      // This should not cause any state updates
      act(() => {
        matchMediaMock.triggerChange(true);
      });

      expect(result.current).toBe(false);
    });
  });

  describe("Edge Cases", () => {
    it("should handle empty query string", () => {
      expect(() => {
        renderHook(() => useMediaQuery(""));
      }).not.toThrow();
    });

    it("should handle complex media queries", () => {
      const complexQuery =
        "(min-width: 768px) and (max-width: 1024px) and (orientation: landscape)";

      expect(() => {
        renderHook(() => useMediaQuery(complexQuery));
      }).not.toThrow();

      expect(window.matchMedia).toHaveBeenCalledWith(complexQuery);
    });

    it("should handle invalid media queries gracefully", () => {
      const invalidQuery = "not a valid query";

      expect(() => {
        renderHook(() => useMediaQuery(invalidQuery));
      }).not.toThrow();
    });
  });
});

describe("useIsMobile", () => {
  beforeEach(() => {
    const matchMediaMock = createMatchMediaMock(false);
    window.matchMedia = jest.fn(() => matchMediaMock as any);
  });

  it("should return true for mobile screens", () => {
    const matchMediaMock = createMatchMediaMock(true);
    window.matchMedia = jest.fn(() => matchMediaMock as any);

    const { result } = renderHook(() => useIsMobile());

    expect(result.current).toBe(true);
    expect(window.matchMedia).toHaveBeenCalledWith("(max-width: 768px)");
  });

  it("should return false for non-mobile screens", () => {
    const matchMediaMock = createMatchMediaMock(false);
    window.matchMedia = jest.fn(() => matchMediaMock as any);

    const { result } = renderHook(() => useIsMobile());

    expect(result.current).toBe(false);
  });

  it("should update when screen size changes", () => {
    const matchMediaMock = createMatchMediaMock(false);
    window.matchMedia = jest.fn(() => matchMediaMock as any);

    const { result } = renderHook(() => useIsMobile());

    expect(result.current).toBe(false);

    act(() => {
      matchMediaMock.triggerChange(true);
    });

    expect(result.current).toBe(true);
  });
});

describe("useIsTablet", () => {
  beforeEach(() => {
    const matchMediaMock = createMatchMediaMock(false);
    window.matchMedia = jest.fn(() => matchMediaMock as any);
  });

  it("should return true for tablet screens", () => {
    const matchMediaMock = createMatchMediaMock(true);
    window.matchMedia = jest.fn(() => matchMediaMock as any);

    const { result } = renderHook(() => useIsTablet());

    expect(result.current).toBe(true);
    expect(window.matchMedia).toHaveBeenCalledWith(
      "(min-width: 769px) and (max-width: 1024px)",
    );
  });

  it("should return false for non-tablet screens", () => {
    const matchMediaMock = createMatchMediaMock(false);
    window.matchMedia = jest.fn(() => matchMediaMock as any);

    const { result } = renderHook(() => useIsTablet());

    expect(result.current).toBe(false);
  });

  it("should update when screen size changes", () => {
    const matchMediaMock = createMatchMediaMock(false);
    window.matchMedia = jest.fn(() => matchMediaMock as any);

    const { result } = renderHook(() => useIsTablet());

    expect(result.current).toBe(false);

    act(() => {
      matchMediaMock.triggerChange(true);
    });

    expect(result.current).toBe(true);
  });
});

describe("useIsDesktop", () => {
  beforeEach(() => {
    const matchMediaMock = createMatchMediaMock(false);
    window.matchMedia = jest.fn(() => matchMediaMock as any);
  });

  it("should return true for desktop screens", () => {
    const matchMediaMock = createMatchMediaMock(true);
    window.matchMedia = jest.fn(() => matchMediaMock as any);

    const { result } = renderHook(() => useIsDesktop());

    expect(result.current).toBe(true);
    expect(window.matchMedia).toHaveBeenCalledWith("(min-width: 1025px)");
  });

  it("should return false for non-desktop screens", () => {
    const matchMediaMock = createMatchMediaMock(false);
    window.matchMedia = jest.fn(() => matchMediaMock as any);

    const { result } = renderHook(() => useIsDesktop());

    expect(result.current).toBe(false);
  });

  it("should update when screen size changes", () => {
    const matchMediaMock = createMatchMediaMock(false);
    window.matchMedia = jest.fn(() => matchMediaMock as any);

    const { result } = renderHook(() => useIsDesktop());

    expect(result.current).toBe(false);

    act(() => {
      matchMediaMock.triggerChange(true);
    });

    expect(result.current).toBe(true);
  });
});

describe("Convenience Hooks Integration", () => {
  it("should have mutually exclusive breakpoints", () => {
    // Mobile
    let matchMediaMock = createMatchMediaMock(true);
    window.matchMedia = jest.fn((query) => {
      if (query === "(max-width: 768px)")
        return { ...matchMediaMock, matches: true } as any;
      return { ...matchMediaMock, matches: false } as any;
    });

    const { result: mobileResult } = renderHook(() => useIsMobile());
    const { result: tabletResult } = renderHook(() => useIsTablet());
    const { result: desktopResult } = renderHook(() => useIsDesktop());

    expect(mobileResult.current).toBe(true);
    expect(tabletResult.current).toBe(false);
    expect(desktopResult.current).toBe(false);
  });
});
