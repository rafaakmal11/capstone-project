import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { WsConnectionState } from "../api/useLiveTelemetry";
import { PlayIcon, ResetIcon, StopIcon } from "../components/Icons";
import { LiveTelemetryPanel } from "../components/LiveTelemetryPanel";
import { StateBanner } from "../components/StateBanner";
import { VideoStage } from "../components/VideoStage";
import type { CurrentSessionStatus, VideoSourceItem } from "../types/traffic";

interface LiveMonitorPageProps {
  liveState: CurrentSessionStatus | null;
  connectionState: WsConnectionState;
  connectionError: string | null;
  onStateUpdate: (next: CurrentSessionStatus) => void;
  onReconnect: () => void;
  onOpenSettings: () => void;
}

export function LiveMonitorPage({
  liveState,
  connectionState,
  connectionError,
  onStateUpdate,
  onReconnect,
  onOpenSettings,
}: LiveMonitorPageProps) {
  const [sources, setSources] = useState<VideoSourceItem[]>([]);
  const [selectedSourceId, setSelectedSourceId] = useState<string>("");
  const [loopFile, setLoopFile] = useState<boolean>(true);
  const [busyAction, setBusyAction] = useState<"start" | "stop" | "reset" | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [loadingSources, setLoadingSources] = useState<boolean>(true);

  useEffect(() => {
    let active = true;
    const loadSources = async () => {
      setLoadingSources(true);
      try {
        const list = await api.listSources();
        if (!active) return;
        setSources(list);
        setSelectedSourceId((prev) => {
          if (prev && list.some((s) => s.id === prev)) return prev;
          const preferred = list.find((s) => s.source === "sample_video.mp4") ?? list[0];
          return preferred ? preferred.id : "";
        });
      } catch {
        // Connection banner already surfaces backend unavailability.
      } finally {
        if (active) setLoadingSources(false);
      }
    };
    void loadSources();
    return () => {
      active = false;
    };
  }, [connectionState]);

  const selectedSource = sources.find((s) => s.id === selectedSourceId) ?? null;
  const isRunning = liveState?.status === "running" || liveState?.status === "starting";

  const handleStart = async () => {
    if (!selectedSource) {
      setActionError("Select a video source first or upload a video in Settings.");
      return;
    }
    setBusyAction("start");
    setActionError(null);
    try {
      const next = await api.startSession({
        source: selectedSource.source,
        source_type: selectedSource.source_type,
        loop_file: selectedSource.source_type === "webcam" ? false : loopFile,
        realtime_pace: true,
      });
      onStateUpdate(next);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to start monitoring session.");
    } finally {
      setBusyAction(null);
    }
  };

  const handleStop = async () => {
    setBusyAction("stop");
    setActionError(null);
    try {
      const next = await api.stopSession();
      onStateUpdate(next);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to stop monitoring session.");
    } finally {
      setBusyAction(null);
    }
  };

  const handleReset = async () => {
    setBusyAction("reset");
    setActionError(null);
    try {
      const next = await api.resetSession();
      onStateUpdate(next);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to reset session counts.");
    } finally {
      setBusyAction(null);
    }
  };

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-1 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-xl sm:text-2xl font-semibold m-0">Live Traffic Monitor</h1>
          <p className="text-sm m-0 mt-1" style={{ color: "var(--text-secondary)" }}>
            {liveState?.session_name
              ? `Session #${liveState.session_id}: ${liveState.session_name}`
              : "Start a local video stream or webcam to run real-time detection, tracking, and counting."}
          </p>
        </div>
        <button type="button" onClick={onOpenSettings} className="btn-secondary self-start sm:self-auto">
          Configure ROI &amp; Thresholds
        </button>
      </div>

      {connectionState === "disconnected" ? (
        <StateBanner
          variant="error"
          title="Cannot connect to backend telemetry"
          description={
            connectionError ||
            "The FastAPI backend is not responding on /ws/live. Start uvicorn and reconnect."
          }
          action={
            <button type="button" onClick={onReconnect} className="btn-primary">
              Reconnect
            </button>
          }
        />
      ) : null}

      {actionError ? (
        <StateBanner
          variant="error"
          title="Session control failed"
          description={actionError}
          action={
            <button type="button" onClick={() => setActionError(null)} className="btn-secondary">
              Dismiss
            </button>
          }
        />
      ) : null}

      {/* Session controls bar */}
      <section aria-label="Monitoring session controls" className="panel-surface p-4">
        <div className="grid grid-cols-1 md:grid-cols-[minmax(220px,1fr)_auto_auto] gap-3 items-end">
          <div>
            <label htmlFor="live-source-select" className="block text-xs font-medium mb-1.5">
              Video Source
            </label>
            <select
              id="live-source-select"
              className="control-input"
              value={selectedSourceId}
              onChange={(e) => setSelectedSourceId(e.target.value)}
              disabled={loadingSources || sources.length === 0}
            >
              {loadingSources ? (
                <option value="">Loading available sources...</option>
              ) : sources.length === 0 ? (
                <option value="">No video sources found</option>
              ) : (
                sources.map((src) => (
                  <option key={src.id} value={src.id}>
                    [{src.source_type}] {src.label}
                  </option>
                ))
              )}
            </select>
          </div>

          <label className="inline-flex items-center gap-2.5 min-h-[44px] px-2 text-sm select-none">
            <input
              type="checkbox"
              checked={loopFile}
              onChange={(e) => setLoopFile(e.target.checked)}
              disabled={selectedSource?.source_type === "webcam"}
              className="w-4 h-4"
            />
            <span>Loop video file</span>
          </label>

          <div className="flex flex-wrap items-center gap-2">
            {isRunning ? (
              <button
                type="button"
                onClick={handleStop}
                disabled={busyAction !== null}
                className="btn-danger flex-1 sm:flex-none"
              >
                <StopIcon />
                <span>{busyAction === "stop" ? "Stopping..." : "Stop"}</span>
              </button>
            ) : (
              <button
                type="button"
                onClick={handleStart}
                disabled={busyAction !== null || !selectedSource || connectionState === "disconnected"}
                className="btn-primary flex-1 sm:flex-none"
              >
                <PlayIcon />
                <span>{busyAction === "start" ? "Starting..." : "Start Monitoring"}</span>
              </button>
            )}

            <button
              type="button"
              onClick={handleReset}
              disabled={busyAction !== null || !liveState?.session_id}
              className="btn-secondary flex-1 sm:flex-none"
            >
              <ResetIcon />
              <span>{busyAction === "reset" ? "Resetting..." : "Reset Counts"}</span>
            </button>
          </div>
        </div>
      </section>

      {/* Main operational workspace: video focal stage + live telemetry */}
      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1.65fr)_minmax(320px,1fr)] gap-5 items-start">
        <VideoStage
          liveState={liveState}
          connectionState={connectionState}
          onReconnect={onReconnect}
          onStartDefault={handleStart}
          canQuickStart={Boolean(selectedSource) && connectionState !== "disconnected"}
        />
        <LiveTelemetryPanel liveState={liveState} />
      </div>
    </div>
  );
}
