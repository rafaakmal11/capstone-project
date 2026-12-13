import { useEffect, useState } from "react";
import { getLatestFrameUrl, getStreamVideoUrl } from "../api/client";
import type { WsConnectionState } from "../api/useLiveTelemetry";
import type { CurrentSessionStatus } from "../types/traffic";

interface VideoStageProps {
  liveState: CurrentSessionStatus | null;
  connectionState: WsConnectionState;
  onReconnect: () => void;
  onStartDefault: () => void;
  canQuickStart: boolean;
}

export function VideoStage({
  liveState,
  connectionState,
  onReconnect,
  onStartDefault,
  canQuickStart,
}: VideoStageProps) {
  const [previewPaused, setPreviewPaused] = useState(false);
  const [streamNonce, setStreamNonce] = useState(1);
  const [streamBroken, setStreamBroken] = useState(false);

  const status = liveState?.status ?? "idle";
  const frameSeq = liveState?.frame_seq ?? 0;
  const sessionId = liveState?.session_id ?? 0;
  const isRunning = status === "running";
  const hasFrame = frameSeq > 0;
  const meta = liveState?.video_metadata;

  useEffect(() => {
    setStreamBroken(false);
    setPreviewPaused(false);
  }, [sessionId]);

  useEffect(() => {
    if (status === "starting") {
      setStreamBroken(false);
    }
  }, [status]);

  const handleTogglePause = () => {
    setPreviewPaused((prev) => !prev);
    setStreamBroken(false);
    setStreamNonce((n) => n + 1);
  };

  const handleRetryStream = () => {
    setStreamBroken(false);
    setStreamNonce((n) => n + 1);
  };

  const imgSrc =
    isRunning && !previewPaused
      ? getStreamVideoUrl(streamNonce + (liveState?.session_id ?? 0) * 1000)
      : getLatestFrameUrl(frameSeq);

  return (
    <section aria-label="Live annotated traffic video" className="panel-surface overflow-hidden">
      <div
        className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 border-b"
        style={{ borderColor: "var(--border-subtle)" }}
      >
        <div className="min-w-0">
          <h2 className="text-sm font-semibold m-0">
            {liveState?.source_label ? `Feed: ${liveState.source_label}` : "Annotated Video Feed"}
          </h2>
          <p className="text-xs m-0 mt-0.5 font-mono-num" style={{ color: "var(--text-secondary)" }}>
            {meta
              ? `${meta.width}x${meta.height} @ ${meta.fps.toFixed(1)} src FPS | Frame #${frameSeq}`
              : "No active stream attached"}
          </p>
        </div>

        <div className="flex items-center gap-2">
          {isRunning && hasFrame ? (
            <button
              type="button"
              onClick={handleTogglePause}
              aria-pressed={previewPaused}
              className="btn-secondary text-xs px-3"
            >
              {previewPaused ? "Resume Preview" : "Pause Preview"}
            </button>
          ) : null}
          {streamBroken ? (
            <button type="button" onClick={handleRetryStream} className="btn-secondary text-xs px-3">
              Reload Stream
            </button>
          ) : null}
        </div>
      </div>

      <div
        className="relative w-full aspect-video flex items-center justify-center"
        style={{ backgroundColor: "#080A0C" }}
      >
        {connectionState === "disconnected" ? (
          <div className="p-6 text-center max-w-md">
            <p className="text-base font-semibold m-0" style={{ color: "#F1F5F8" }}>
              Backend connection lost
            </p>
            <p className="text-sm mt-2 m-0" style={{ color: "#A7B4C0" }}>
              Ensure the FastAPI server is running on port 8000, then reconnect to resume live telemetry and footage.
            </p>
            <button type="button" onClick={onReconnect} className="btn-primary mt-4">
              Reconnect Now
            </button>
          </div>
        ) : status === "error" ? (
          <div className="p-6 text-center max-w-md" role="alert">
            <p className="text-base font-semibold m-0" style={{ color: "#F87171" }}>
              Video source error
            </p>
            <p className="text-sm mt-2 m-0" style={{ color: "#D6DFE6" }}>
              {liveState?.error_message || "Unable to decode frames from the selected video source."}
            </p>
          </div>
        ) : status === "starting" || (isRunning && !hasFrame) ? (
          <div className="p-6 text-center max-w-md" role="status" aria-live="polite">
            <p className="text-base font-semibold m-0" style={{ color: "#F1F5F8" }}>
              Initializing detection pipeline
            </p>
            <p className="text-sm mt-2 m-0" style={{ color: "#A7B4C0" }}>
              Opening video source and warming up YOLOv8 + ByteTrack inference worker.
            </p>
          </div>
        ) : hasFrame && !streamBroken ? (
          <>
            <img
              key={`${isRunning && !previewPaused ? "mjpeg" : "still"}-${streamNonce}-${liveState?.session_id ?? 0}`}
              src={imgSrc}
              alt="Live annotated traffic video showing vehicle bounding boxes, tracking IDs, virtual counting line, and ROI boundary"
              width={meta?.width ?? 1280}
              height={meta?.height ?? 720}
              fetchPriority="high"
              onError={() => {
                if (isRunning && !previewPaused) {
                  setStreamBroken(true);
                }
              }}
              className="w-full h-full object-contain block"
            />
            {previewPaused && isRunning ? (
              <div
                className="absolute bottom-3 left-3 px-3 py-1.5 rounded-[4px] text-xs font-medium"
                style={{
                  backgroundColor: "rgba(14, 17, 20, 0.88)",
                  color: "#F1F5F8",
                  border: "1px solid #647485",
                }}
              >
                Preview paused. Backend detection and counting remain active.
              </div>
            ) : null}
          </>
        ) : streamBroken ? (
          <div className="p-6 text-center max-w-md" role="alert">
            <p className="text-base font-semibold m-0" style={{ color: "#F5B041" }}>
              Video stream interrupted
            </p>
            <p className="text-sm mt-2 m-0" style={{ color: "#A7B4C0" }}>
              The MJPEG image stream disconnected while monitoring was active.
            </p>
            <button type="button" onClick={handleRetryStream} className="btn-primary mt-4">
              Reload Video Stream
            </button>
          </div>
        ) : (
          <div className="p-6 text-center max-w-md">
            <p className="text-base font-semibold m-0" style={{ color: "#F1F5F8" }}>
              No monitoring session running
            </p>
            <p className="text-sm mt-2 m-0" style={{ color: "#A7B4C0" }}>
              Pick a sample clip, uploaded traffic recording, or webcam above and start monitoring to inspect live detections, tracking IDs, and line counts.
            </p>
            {canQuickStart ? (
              <button type="button" onClick={onStartDefault} className="btn-primary mt-4">
                Start Selected Source
              </button>
            ) : null}
          </div>
        )}
      </div>
    </section>
  );
}
