/**
 * Custom hook for Server-Sent Events (SSE) connection
 * Handles connection, reconnection, and event parsing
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
}

export const useEventSource = (
  url: string | null,
  options: UseEventSourceOptions = {},
) => {
  const { onEvent, onError, onComplete, autoConnect = true } = options;
  const [isConnected, setIsConnected] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const eventSourceRef = useRef<EventSource | null>(null);

  const connect = () => {
    if (!url) return;

    // Close existing connection
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
    }

    try {
      const eventSource = new EventSource(url);
      eventSourceRef.current = eventSource;

      eventSource.onopen = () => {
        setIsConnected(true);
        setError(null);
      };

      eventSource.onmessage = (event) => {
        try {
          const data: SSEEvent = JSON.parse(event.data);

          // Handle completion event
          if (data.type === "complete") {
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
        const error = new Error("Connection to server lost");
        setError(error);
        setIsConnected(false);
        onError?.(error);
        eventSource.close();
      };
    } catch (err) {
      const error = err instanceof Error ? err : new Error("Failed to connect");
      setError(error);
      onError?.(error);
    }
  };

  const disconnect = () => {
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
      setIsConnected(false);
    }
  };

  useEffect(() => {
    if (autoConnect && url) {
      connect();
    }

    return () => {
      disconnect();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url, autoConnect]);

  return {
    isConnected,
    error,
    connect,
    disconnect,
  };
};
