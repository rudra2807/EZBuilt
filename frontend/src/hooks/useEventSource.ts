/**
 * Custom hook for Server-Sent Events (SSE) connection
 * Handles connection, reconnection, and event parsing with automatic retry
 */

import { useEffect, useRef, useState } from "react";

export interface SSEEvent {
  type: string;
  [key: string]: any;
}

interface UseEventSourceOptions {
  onEvent?: (event: SSEEvent) => void;
  onError?: (error: Error) => void;
  onComplete?: () => void;
  autoConnect?: boolean;
  maxRetries?: number;
  retryDelay?: number;
}

export const useEventSource = (
  url: string | null,
  options: UseEventSourceOptions = {},
) => {
  const {
    onEvent,
    onError,
    onComplete,
    autoConnect = true,
    maxRetries = 3,
    retryDelay = 1000,
  } = options;

  const [isConnected, setIsConnected] = useState(false);
  const [isReconnecting, setIsReconnecting] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const [retryCount, setRetryCount] = useState(0);

  const eventSourceRef = useRef<EventSource | null>(null);
  const retryTimeoutRef = useRef<NodeJS.Timeout | null>(null);
  const isCompletedRef = useRef(false);

  const connect = () => {
    if (!url) return;

    // Clear any pending retry
    if (retryTimeoutRef.current) {
      clearTimeout(retryTimeoutRef.current);
      retryTimeoutRef.current = null;
    }

    // Close existing connection
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
    }

    try {
      const eventSource = new EventSource(url);
      eventSourceRef.current = eventSource;

      eventSource.onopen = () => {
        setIsConnected(true);
        setIsReconnecting(false);
        setError(null);
        setRetryCount(0); // Reset retry count on successful connection
      };

      eventSource.onmessage = (event) => {
        try {
          const data: SSEEvent = JSON.parse(event.data);

          // Handle completion event
          if (data.type === "complete") {
            isCompletedRef.current = true;
            eventSource.close();
            setIsConnected(false);
            onComplete?.();
          }

          onEvent?.(data);
        } catch (err) {
          console.error("Failed to parse SSE event:", err);
        }
      };

      eventSource.onerror = (err) => {
        console.error("SSE error:", err);
        eventSource.close();
        setIsConnected(false);

        // Don't retry if stream completed successfully
        if (isCompletedRef.current) {
          return;
        }

        // Attempt automatic reconnection
        if (retryCount < maxRetries) {
          const delay = retryDelay * Math.pow(2, retryCount); // Exponential backoff
          setIsReconnecting(true);
          setRetryCount((prev) => prev + 1);

          console.log(
            `Reconnecting in ${delay}ms (attempt ${retryCount + 1}/${maxRetries})...`,
          );

          retryTimeoutRef.current = setTimeout(() => {
            connect();
          }, delay);
        } else {
          // Max retries reached
          const error = new Error(
            "Connection lost. Maximum retry attempts reached.",
          );
          setError(error);
          setIsReconnecting(false);
          onError?.(error);
        }
      };
    } catch (err) {
      const error = err instanceof Error ? err : new Error("Failed to connect");
      setError(error);
      onError?.(error);
    }
  };

  const disconnect = () => {
    // Clear any pending retry
    if (retryTimeoutRef.current) {
      clearTimeout(retryTimeoutRef.current);
      retryTimeoutRef.current = null;
    }

    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
      setIsConnected(false);
      setIsReconnecting(false);
    }
  };

  useEffect(() => {
    if (autoConnect && url) {
      isCompletedRef.current = false; // Reset completion flag
      setRetryCount(0); // Reset retry count
      connect();
    }

    return () => {
      disconnect();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url, autoConnect]);

  return {
    isConnected,
    isReconnecting,
    error,
    retryCount,
    connect,
    disconnect,
  };
};
