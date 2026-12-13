import { useEffect, useRef, useState } from "react";
import { api, formatSourceOptionLabel } from "../api/client";
import type { WsConnectionState } from "../api/useLiveTelemetry";
import { CctvConnectPanel } from "../components/CctvConnectPanel";
import { LiveCameraIcon, PlayIcon, ResetIcon, StopIcon, UploadIcon } from "../components/Icons";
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
  const [busyAction, setBusyAction] = useState<"start" | "stop" | "reset" | "upload" | null>(null);
  const [feedback, setFeedback] = useState<{ kind: "error" | "success"; text: string } | null>(null);
  const [showCctv, setShowCctv] = useState<boolean>(false);
  const [loadingSources, setLoadingSources] = useState<boolean>(true);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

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
          if (liveState?.source_label) {
            const matchActive = list.find(
              (s) => s.source === liveState.source_label || (s.source_type === "cctv" && s.label === liveState.source_label)
            );
            if (matchActive) return matchActive.id;
          }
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
  }, [connectionState, liveState?.source_label]);

  const selectedSource = sources.find((s) => s.id === selectedSourceId) ?? null;
  const isRunning = liveState?.status === "running" || liveState?.status === "starting";
  const selectedDiffersFromRunning =
    isRunning &&
    selectedSource !== null &&
    liveState?.source_label !== null &&
    (selectedSource.source_type === "cctv" ? selectedSource.label : selectedSource.source) !==
      liveState?.source_label;
  const isLiveFeedSelected = selectedSource?.source_type === "webcam" || selectedSource?.source_type === "cctv";

  const handleStartSource = async (targetSource: VideoSourceItem | null = selectedSource) => {
    if (!targetSource) {
      setFeedback({
        kind: "error",
        text: "Select a video source first or upload an MP4 video file.",
      });
      return;
    }
    setBusyAction("start");
    setFeedback(null);
    try {
      const next = await api.startSession({
        source: targetSource.source,
        source_type: targetSource.source_type,
        loop_file:
          targetSource.source_type === "webcam" || targetSource.source_type === "cctv" ? false : loopFile,
        realtime_pace: true,
      });
      onStateUpdate(next);
    } catch (err) {
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "Failed to start monitoring session.",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const refreshSources = async (selectId?: string) => {
    const list = await api.listSources();
    setSources(list);
    if (selectId) setSelectedSourceId(selectId);
  };

  const handleStartCctv = async (source: string, name: string) => {
    const next = await api.startSession({
      source,
      source_type: "cctv",
      name,
      loop_file: false,
      realtime_pace: true,
    });
    onStateUpdate(next);
    await refreshSources();
    setShowCctv(false);
    setFeedback({
      kind: "success",
      text: `Connecting to "${name}". The first frame can take a few seconds to arrive.`,
    });
  };

  const handleStop = async () => {
    setBusyAction("stop");
    setFeedback(null);
    try {
      const next = await api.stopSession();
      onStateUpdate(next);
    } catch (err) {
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "Failed to stop monitoring session.",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleReset = async () => {
    setBusyAction("reset");
    setFeedback(null);
    try {
      const next = await api.resetSession();
      onStateUpdate(next);
      setFeedback({
        kind: "success",
        text: "Vehicle counts reset and a fresh monitoring session has started.",
      });
    } catch (err) {
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "Failed to reset session counts.",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleQuickFileSelected = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;

    setBusyAction("upload");
    setFeedback(null);
    try {
      const res = await api.uploadVideo(file);
      const updatedList = await api.listSources();
      setSources(updatedList);
      const uploadedId = `upload:${res.filename}`;
      setSelectedSourceId(uploadedId);
      setFeedback({
        kind: "success",
        text: `Uploaded "${file.name}" (${res.metadata.width}x${res.metadata.height}, ${res.metadata.fps.toFixed(1)} FPS). Click Start Monitoring to analyze it.`,
      });
    } catch (err) {
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "Video upload failed.",
      });
    } finally {
      setBusyAction(null);
    }
  };

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold m-0">Live Traffic Monitor</h1>
          <p className="text-sm sm:text-base m-0 mt-1" style={{ color: "var(--text-secondary)" }}>
            {liveState?.session_name
              ? `Active session #${liveState.session_id}: ${liveState.session_name}`
              : "Choose a traffic video or webcam below to detect, track, and count vehicles in real time."}
          </p>
        </div>
        <button
          type="button"
          onClick={onOpenSettings}
          className="btn-secondary self-start sm:self-auto"
        >
          Edit ROI &amp; Counting Line
        </button>
      </div>

      {connectionState === "disconnected" ? (
        <StateBanner
          variant="error"
          title="Cannot reach the FastAPI backend"
          description={
            connectionError ||
            "The backend server on port 8000 is offline. Start uvicorn in your terminal and click Reconnect."
          }
          action={
            <button type="button" onClick={onReconnect} className="btn-primary">
              Reconnect
            </button>
          }
        />
      ) : null}

      {feedback ? (
        <StateBanner
          variant={feedback.kind}
          title={feedback.kind === "error" ? "Action could not be completed" : "Done"}
          description={feedback.text}
          action={
            <button type="button" onClick={() => setFeedback(null)} className="btn-secondary">
              Dismiss
            </button>
          }
        />
      ) : null}

      {/* Friendly control bar with direct Upload + Switch Video */}
      <section aria-label="Monitoring session controls" className="panel-surface p-4 sm:p-5">
        <div className="grid grid-cols-1 lg:grid-cols-[minmax(240px,1fr)_auto_auto] gap-4 items-end">
          <div>
            <label htmlFor="live-source-select" className="block text-sm font-semibold mb-1.5">
              Traffic Video Source
            </label>
            <div className="flex flex-col sm:flex-row gap-2">
              <select
                id="live-source-select"
                className="control-input flex-1"
                value={selectedSourceId}
                onChange={(e) => setSelectedSourceId(e.target.value)}
                disabled={loadingSources || sources.length === 0 || busyAction === "upload"}
              >
                {loadingSources ? (
                  <option value="">Loading available video sources...</option>
                ) : sources.length === 0 ? (
                  <option value="">No video sources found</option>
                ) : (
                  sources.map((src) => (
                    <option key={src.id} value={src.id}>
                      {formatSourceOptionLabel(src)}
                    </option>
                  ))
                )}
              </select>

              <input
                ref={fileInputRef}
                id="quick-upload-video"
                type="file"
                accept=".mp4,.avi,.mov,.mkv,.webm,video/*"
                onChange={handleQuickFileSelected}
                className="sr-only"
              />
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                disabled={busyAction !== null || connectionState === "disconnected"}
                className="btn-secondary shrink-0"
              >
                <UploadIcon />
                <span>{busyAction === "upload" ? "Uploading..." : "Upload Video"}</span>
              </button>
              <button
                type="button"
                onClick={() => setShowCctv((v) => !v)}
                aria-expanded={showCctv}
                aria-controls="cctv-connect-region"
                disabled={connectionState === "disconnected"}
                className="btn-secondary shrink-0"
              >
                <LiveCameraIcon />
                <span>{showCctv ? "Hide CCTV" : "Connect CCTV"}</span>
              </button>
            </div>
          </div>

          <label className="inline-flex items-center gap-2.5 min-h-[44px] px-1 text-sm font-medium select-none">
            <input
              type="checkbox"
              checked={loopFile}
              onChange={(e) => setLoopFile(e.target.checked)}
              disabled={isLiveFeedSelected}
              className="w-4 h-4"
            />
            <span>Repeat video continuously</span>
          </label>

          <div className="flex flex-wrap items-center gap-2.5">
            {selectedDiffersFromRunning ? (
              <button
                type="button"
                onClick={() => void handleStartSource(selectedSource)}
                disabled={busyAction !== null}
                className="btn-primary flex-1 sm:flex-none"
              >
                <PlayIcon />
                <span>{busyAction === "start" ? "Switching..." : "Switch Video"}</span>
              </button>
            ) : null}

            {isRunning ? (
              <button
                type="button"
                onClick={handleStop}
                disabled={busyAction !== null}
                className="btn-danger flex-1 sm:flex-none"
              >
                <StopIcon />
                <span>{busyAction === "stop" ? "Stopping..." : "Stop Monitoring"}</span>
              </button>
            ) : (
              <button
                type="button"
                onClick={() => void handleStartSource(selectedSource)}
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

      {showCctv ? (
        <div id="cctv-connect-region">
          <CctvConnectPanel
            sources={sources}
            disabled={busyAction !== null || connectionState === "disconnected"}
            onSourcesChanged={refreshSources}
            onStartLive={handleStartCctv}
            onClose={() => setShowCctv(false)}
          />
        </div>
      ) : null}

      {/* Main workspace: video stage + live statistics */}
      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1.6fr)_minmax(340px,1fr)] gap-5 items-start">
        <VideoStage
          liveState={liveState}
          connectionState={connectionState}
          onReconnect={onReconnect}
          onStartDefault={() => void handleStartSource(selectedSource)}
          canQuickStart={Boolean(selectedSource) && connectionState !== "disconnected"}
        />
        <LiveTelemetryPanel liveState={liveState} />
      </div>
    </div>
  );
}
