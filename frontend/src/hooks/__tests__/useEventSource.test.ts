/**
 * Tests for useEventSource Hook
 *
 * Tests SSE connection, reconnection, and error handling
 */

import { renderHook, act, waitFor } from "@testing-library/react";
import { useEventSource } from "../useEventSource";

// Mock EventSource
class MockEventSource {
  static instances: MockEventSource[] = [];

  url: string;
  onopen: ((event: Event) => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  readyState: number = 0;

  constructor(url: string) {
    this.url = url;
    MockEventSource.instances.push(this);
    // Simulate async connection
    setTimeout(() => {
      this.readyState = 1;
      this.onopen?.(new Event("open"));
    }, 10);
  }

  close() {
    this.readyState = 2;
  }

  // Test helpers
  simulateMessage(data: unknown) {
    const event = new MessageEvent("message", {
      data: JSON.stringify(data),
    });
    this.onmessage?.(event);
  }

  simulateError() {
    this.onerror?.(new Event("error"));
  }
}

global.EventSource = MockEventSource as unknown as typeof EventSource;

describe("useEventSource", () => {
  let consoleErrorSpy: jest.SpyInstance;
  let consoleLogSpy: jest.SpyInstance;

  beforeEach(() => {
    jest.clearAllMocks();
    jest.useFakeTimers();
    MockEventSource.instances = [];
    consoleErrorSpy = jest.spyOn(console, "error").mockImplementation(() => {});
    consoleLogSpy = jest.spyOn(console, "log").mockImplementation(() => {});
  });

  afterEach(() => {
    act(() => {
      jest.runOnlyPendingTimers();
    });
    jest.useRealTimers();
    consoleErrorSpy.mockRestore();
    consoleLogSpy.mockRestore();
  });

  describe("Connection", () => {
    it("should connect when URL is provided", async () => {
      const { result } = renderHook(() =>
        useEventSource("http://test.com/stream", {}),
      );

      expect(result.current.isConnected).toBe(false);

      act(() => {
        jest.advanceTimersByTime(10);
      });

      await waitFor(() => {
        expect(result.current.isConnected).toBe(true);
      });
    });

    it("should not connect when URL is null", () => {
      const { result } = renderHook(() => useEventSource(null, {}));

      expect(result.current.isConnected).toBe(false);
    });

    it("should not connect when autoConnect is false", () => {
      const { result } = renderHook(() =>
        useEventSource("http://test.com/stream", { autoConnect: false }),
      );

      expect(result.current.isConnected).toBe(false);
    });

    it("should call onEvent when message received", async () => {
      const onEvent = jest.fn();
      const { result } = renderHook(() =>
        useEventSource("http://test.com/stream", { onEvent }),
      );

      act(() => {
        jest.advanceTimersByTime(10);
      });

      await waitFor(() => {
        expect(result.current.isConnected).toBe(true);
      });

      // Simulate message
      const mockES = MockEventSource.instances[0];
      act(() => {
        mockES.simulateMessage({ type: "test", data: "hello" });
      });

      expect(onEvent).toHaveBeenCalledWith({ type: "test", data: "hello" });
    });

    it("should call onComplete when complete event received", async () => {
      const onComplete = jest.fn();
      const { result } = renderHook(() =>
        useEventSource("http://test.com/stream", { onComplete }),
      );

      act(() => {
        jest.advanceTimersByTime(10);
      });

      await waitFor(() => {
        expect(result.current.isConnected).toBe(true);
      });

      // Simulate complete message
      const mockES = MockEventSource.instances[0];
      act(() => {
        mockES.simulateMessage({ type: "complete" });
      });

      expect(onComplete).toHaveBeenCalled();
      expect(result.current.isConnected).toBe(false);
    });
  });

  describe("Reconnection", () => {
    it("should attempt reconnection on error", async () => {
      const onError = jest.fn();
      const { result } = renderHook(() =>
        useEventSource("http://test.com/stream", { onError }),
      );

      act(() => {
        jest.advanceTimersByTime(10);
      });

      await waitFor(() => {
        expect(result.current.isConnected).toBe(true);
      });

      // Simulate error
      const mockES = MockEventSource.instances[0];
      act(() => {
        mockES.simulateError();
      });

      expect(result.current.isConnected).toBe(false);
      expect(result.current.isReconnecting).toBe(true);
      expect(result.current.retryCount).toBe(1);

      // Wait for first retry (1000ms)
      act(() => {
        jest.advanceTimersByTime(1000);
      });

      // Should attempt reconnection
      expect(MockEventSource.instances.length).toBeGreaterThan(
        1,
      );
    });

    it("should use exponential backoff for retries", async () => {
      const { result } = renderHook(() =>
        useEventSource("http://test.com/stream", {}),
      );

      act(() => {
        jest.advanceTimersByTime(10);
      });

      await waitFor(() => {
        expect(result.current.isConnected).toBe(true);
      });

      // First error - retry in 1s
      const mockES1 = MockEventSource.instances[0];
      act(() => {
        mockES1.simulateError();
      });

      expect(result.current.retryCount).toBe(1);

      act(() => {
        jest.advanceTimersByTime(1000);
      });

      // Second error - retry in 2s
      const mockES2 = MockEventSource.instances[1];
      act(() => {
        mockES2.simulateError();
      });

      expect(result.current.retryCount).toBe(2);

      act(() => {
        jest.advanceTimersByTime(2000);
      });

      await waitFor(() => {
        expect(MockEventSource.instances.length).toBeGreaterThanOrEqual(3);
      });

      // Third error - retry in 4s
      const mockES3 = MockEventSource.instances[2];
      act(() => {
        mockES3.simulateError();
      });

      expect(result.current.retryCount).toBe(3);
    });

    it("should stop retrying after max attempts", async () => {
      const onError = jest.fn();
      const { result } = renderHook(() =>
        useEventSource("http://test.com/stream", { onError, maxRetries: 3 }),
      );

      act(() => {
        jest.advanceTimersByTime(10);
      });

      await waitFor(() => {
        expect(result.current.isConnected).toBe(true);
      });

      // Simulate 3 errors
      for (let i = 0; i < 3; i++) {
        const mockES = MockEventSource.instances[i];
        act(() => {
          mockES.simulateError();
        });

        const delay = 1000 * Math.pow(2, i);
        act(() => {
          jest.advanceTimersByTime(delay);
        });
      }

      // Fourth error should not retry
      const mockES = MockEventSource.instances[3];
      act(() => {
        mockES.simulateError();
      });

      expect(result.current.error).toBeTruthy();
      expect(result.current.error?.message).toContain(
        "Maximum retry attempts reached",
      );
      expect(result.current.isReconnecting).toBe(false);
    });

    it("should not retry if stream completed successfully", async () => {
      const { result } = renderHook(() =>
        useEventSource("http://test.com/stream", {}),
      );

      act(() => {
        jest.advanceTimersByTime(10);
      });

      await waitFor(() => {
        expect(result.current.isConnected).toBe(true);
      });

      // Simulate complete
      const mockES = MockEventSource.instances[0];
      act(() => {
        mockES.simulateMessage({ type: "complete" });
      });

      // Simulate error after complete
      act(() => {
        mockES.simulateError();
      });

      // Should not retry
      expect(result.current.isReconnecting).toBe(false);
      expect(result.current.retryCount).toBe(0);
    });

    it("should reset retry count when the stream successfully resumes", async () => {
      const { result } = renderHook(() =>
        useEventSource("http://test.com/stream", {}),
      );

      act(() => {
        jest.advanceTimersByTime(10);
      });

      await waitFor(() => {
        expect(result.current.isConnected).toBe(true);
      });

      // Simulate error
      const mockES1 = MockEventSource.instances[0];
      act(() => {
        mockES1.simulateError();
      });

      expect(result.current.retryCount).toBe(1);

      // Wait for retry
      act(() => {
        jest.advanceTimersByTime(1000);
        jest.advanceTimersByTime(10); // Connection time
      });

      const mockES2 = MockEventSource.instances[1];
      act(() => {
        mockES2.simulateMessage({ type: "test", data: "ok" });
      });

      // Should reset retry count once events are flowing again
      await waitFor(() => {
        expect(result.current.retryCount).toBe(0);
      });
    });
  });

  describe("Cleanup", () => {
    it("should close connection on unmount", async () => {
      const { result, unmount } = renderHook(() =>
        useEventSource("http://test.com/stream", {}),
      );

      act(() => {
        jest.advanceTimersByTime(10);
      });

      await waitFor(() => {
        expect(result.current.isConnected).toBe(true);
      });

      const mockES = MockEventSource.instances[0];
      const closeSpy = jest.spyOn(mockES, "close");

      unmount();

      expect(closeSpy).toHaveBeenCalled();
    });

    it("should clear pending retry on unmount", async () => {
      const { result, unmount } = renderHook(() =>
        useEventSource("http://test.com/stream", {}),
      );

      act(() => {
        jest.advanceTimersByTime(10);
      });

      await waitFor(() => {
        expect(result.current.isConnected).toBe(true);
      });

      // Simulate error to trigger retry
      const mockES = MockEventSource.instances[0];
      act(() => {
        mockES.simulateError();
      });

      expect(result.current.isReconnecting).toBe(true);

      // Unmount before retry happens
      unmount();

      // Advance time - retry should not happen
      act(() => {
        jest.advanceTimersByTime(1000);
      });

      expect(MockEventSource.instances.length).toBe(1);
    });
  });

  describe("URL Changes", () => {
    it("should reconnect when URL changes", async () => {
      const { result, rerender } = renderHook(
        ({ url }) => useEventSource(url, {}),
        { initialProps: { url: "http://test.com/stream1" } },
      );

      act(() => {
        jest.advanceTimersByTime(10);
      });

      await waitFor(() => {
        expect(result.current.isConnected).toBe(true);
      });

      expect(MockEventSource.instances.length).toBe(1);

      // Change URL
      rerender({ url: "http://test.com/stream2" });

      act(() => {
        jest.advanceTimersByTime(10);
      });

      // Should create new connection
      expect(MockEventSource.instances.length).toBe(2);
    });

    it("should disconnect when URL becomes null", async () => {
      const { result, rerender } = renderHook(
        ({ url }) => useEventSource(url, {}),
        { initialProps: { url: "http://test.com/stream" as string | null } },
      );

      act(() => {
        jest.advanceTimersByTime(10);
      });

      await waitFor(() => {
        expect(result.current.isConnected).toBe(true);
      });

      // Set URL to null
      rerender({ url: null });

      expect(result.current.isConnected).toBe(false);
    });
  });
});

