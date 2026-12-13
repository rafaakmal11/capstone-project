import { useCallback, useEffect, useRef, useState } from "react";
import type { CurrentSessionStatus } from "../types/traffic";
import { api, getWebSocketUrl } from "./client";

export type WsConnectionState = "connecting" | "connected" | "reconnecting" | "disconnected";

interface UseLiveTelemetryResult {
  liveState: CurrentSessionStatus | null;
  connectionState: WsConnectionState;
  connectionError: string | null;
  applyStateUpdate: (next: CurrentSessionStatus) => void;
  reconnectNow: () => void;
}

export function useLiveTelemetry(): UseLiveTelemetryResult {
  const [liveState, setLiveState] = useState<CurrentSessionStatus | null>(null);
  const [connectionState, setConnectionState] = useState<WsConnectionState>("connecting");
  const [connectionError, setConnectionError] = useState<string | null>(null);
  const [reconnectTick, setReconnectTick] = useState(0);

  const attemptRef = useRef(0);
  const wsRef = useRef<WebSocket | null>(null);
  const timerRef = useRef<number | null>(null);

  const applyStateUpdate = useCallback((next: CurrentSessionStatus) => {
    setLiveState(next);
  }, []);

  const reconnectNow = useCallback(() => {
    attemptRef.current = 0;
    setConnectionError(null);
    setConnectionState("connecting");
    setReconnectTick((n) => n + 1);
  }, []);

  useEffect(() => {
    let disposed = false;

    const hydrateRest = async () => {
      try {
        const snapshot = await api.getCurrentSession();
        if (!disposed) {
          setLiveState(snapshot);
          setConnectionError(null);
        }
      } catch (err) {
        if (!disposed) {
          setConnectionError(
            err instanceof Error
              ? err.message
              : "Backend server unreachable at /api/sessions/current"
          );
        }
      }
    };

    const connect = () => {
      if (disposed) return;
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
        timerRef.current = null;
      }

      setConnectionState(attemptRef.current === 0 ? "connecting" : "reconnecting");
      const ws = new WebSocket(getWebSocketUrl());
      wsRef.current = ws;

      ws.onopen = () => {
        if (disposed) return;
        attemptRef.current = 0;
        setConnectionState("connected");
        setConnectionError(null);
      };

      ws.onmessage = (event) => {
        if (disposed) return;
        try {
          const parsed = JSON.parse(event.data);
          if (parsed && parsed.type === "pong") return;
          setLiveState(parsed as CurrentSessionStatus);
        } catch {
          // Ignore malformed frames.
        }
      };

      ws.onerror = () => {
        if (!disposed) {
          setConnectionError("Live telemetry socket could not reach the FastAPI backend.");
        }
      };

      ws.onclose = () => {
        if (disposed) return;
        wsRef.current = null;
        attemptRef.current += 1;
        const delayMs = Math.min(8000, 1000 * Math.pow(2, attemptRef.current - 1));
        setConnectionState(attemptRef.current >= 3 ? "disconnected" : "reconnecting");
        timerRef.current = window.setTimeout(connect, delayMs);
      };
    };

    void hydrateRest();
    connect();

    return () => {
      disposed = true;
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
    };
  }, [reconnectTick]);

  return {
    liveState,
    connectionState,
    connectionError,
    applyStateUpdate,
    reconnectNow,
  };
}
