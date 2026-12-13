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

const LEGEND_ITEMS = [
  { label: "Car", color: "#1EAAEB" },
  { label: "Motorcycle", color: "#F5BE1E" },
  { label: "Bus", color: "#3CC85A" },
  { label: "Truck", color: "#F06E3C" },
];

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
        className="flex flex-wrap items-center justify-between gap-3 px-4 sm:px-5 py-3 border-b"
        style={{ borderColor: "var(--border-subtle)" }}
      >
        <div className="min-w-0">
          <h2 className="text-base font-semibold m-0">
            {liveState?.source_label ? `Active Video: ${liveState.source_label}` : "Live Traffic Video"}
          </h2>
          <p className="text-sm m-0 mt-0.5 font-mono-num" style={{ color: "var(--text-secondary)" }}>
            {meta
              ? `${meta.width} x ${meta.height} px | ${meta.fps.toFixed(1)} FPS source | Frame #${frameSeq}`
              : "Waiting for a video source to start"}
          </p>
        </div>

        <div className="flex items-center gap-2">
          {isRunning && hasFrame ? (
            <button
              type="button"
              onClick={handleTogglePause}
              aria-pressed={previewPaused}
              className="btn-secondary text-sm px-3.5"
            >
              {previewPaused ? "Resume Video" : "Pause Video"}
            </button>
          ) : null}
          {streamBroken ? (
            <button type="button" onClick={handleRetryStream} className="btn-secondary text-sm px-3.5">
              Reload Video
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
            <p className="text-lg font-semibold m-0" style={{ color: "#F1F5F8" }}>
              Backend server disconnected
            </p>
            <p className="text-sm mt-2 m-0 leading-relaxed" style={{ color: "#A7B4C0" }}>
              Make sure the FastAPI server is running on port 8000, then click below to reconnect.
            </p>
            <button type="button" onClick={onReconnect} className="btn-primary mt-4">
              Reconnect Now
            </button>
          </div>
        ) : status === "error" ? (
          <div className="p-6 text-center max-w-md" role="alert">
            <p className="text-lg font-semibold m-0" style={{ color: "#F87171" }}>
              Could not open video source
            </p>
            <p className="text-sm mt-2 m-0 leading-relaxed" style={{ color: "#D6DFE6" }}>
              {liveState?.error_message || "Unable to decode frames from the selected video source."}
            </p>
          </div>
        ) : status === "starting" || (isRunning && !hasFrame) ? (
          <div className="p-6 text-center max-w-md" role="status" aria-live="polite">
            <p className="text-lg font-semibold m-0" style={{ color: "#F1F5F8" }}>
              Starting computer vision engine...
            </p>
            <p className="text-sm mt-2 m-0 leading-relaxed" style={{ color: "#A7B4C0" }}>
              Loading YOLOv8 vehicle detector and opening the video stream. This usually takes 1 to 2 seconds.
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
                className="absolute bottom-3 left-3 px-3.5 py-2 rounded-[4px] text-sm font-medium"
                style={{
                  backgroundColor: "rgba(14, 17, 20, 0.90)",
                  color: "#F1F5F8",
                  border: "1px solid #647485",
                }}
              >
                Video preview paused. Vehicle tracking and counting continue in the background.
              </div>
            ) : null}
          </>
        ) : streamBroken ? (
          <div className="p-6 text-center max-w-md" role="alert">
            <p className="text-lg font-semibold m-0" style={{ color: "#F5B041" }}>
              Video preview interrupted
            </p>
            <p className="text-sm mt-2 m-0 leading-relaxed" style={{ color: "#A7B4C0" }}>
              The browser video feed stopped updating while monitoring was still active.
            </p>
            <button type="button" onClick={handleRetryStream} className="btn-primary mt-4">
              Reload Video Feed
            </button>
          </div>
        ) : (
          <div className="p-6 text-center max-w-md">
            <p className="text-lg font-semibold m-0" style={{ color: "#F1F5F8" }}>
              Ready to monitor traffic
            </p>
            <p className="text-sm mt-2 m-0 leading-relaxed" style={{ color: "#A7B4C0" }}>
              Choose a sample traffic video, upload your own MP4 recording, or select your webcam above, then press Start Monitoring.
            </p>
            {canQuickStart ? (
              <button type="button" onClick={onStartDefault} className="btn-primary mt-5 px-5">
                Start Selected Video
              </button>
            ) : null}
          </div>
        )}
      </div>

      {/* Clear color legend matching OpenCV bounding-box & overlay colors */}
      <div
        className="px-4 sm:px-5 py-3 border-t flex flex-wrap items-center gap-x-5 gap-y-2 text-sm"
        style={{ borderColor: "var(--border-subtle)", backgroundColor: "var(--bg-elevated)" }}
      >
        <span className="font-medium" style={{ color: "var(--text-secondary)" }}>
          Overlay Guide:
        </span>
        {LEGEND_ITEMS.map((item) => (
          <span key={item.label} className="inline-flex items-center gap-2">
            <span
              aria-hidden="true"
              className="w-3 h-3 rounded-[2px] inline-block shrink-0"
              style={{ backgroundColor: item.color }}
            />
            <span>{item.label}</span>
          </span>
        ))}
        <span className="inline-flex items-center gap-2" style={{ color: "var(--text-secondary)" }}>
          <span
            aria-hidden="true"
            className="w-4 h-0.5 inline-block"
            style={{ backgroundColor: "#F0F0F0" }}
          />
          <span>Counting Line (IN / OUT)</span>
        </span>
      </div>
    </section>
  );
}
