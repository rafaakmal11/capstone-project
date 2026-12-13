import { useEffect, useMemo, useState } from "react";
import { api, formatSourceOptionLabel } from "../api/client";
import { CctvConnectPanel } from "../components/CctvConnectPanel";
import { GeometryEditor } from "../components/GeometryEditor";
import { LiveCameraIcon, PlayIcon, ResetIcon, UploadIcon } from "../components/Icons";
import { StateBanner } from "../components/StateBanner";
import type {
  CurrentSessionStatus,
  ModelPreset,
  PipelineConfig,
  VideoSourceItem,
} from "../types/traffic";

interface SettingsPageProps {
  liveState: CurrentSessionStatus | null;
  onStateUpdate: (next: CurrentSessionStatus) => void;
  onGoToLive: () => void;
}

export function SettingsPage({
  liveState,
  onStateUpdate,
  onGoToLive,
}: SettingsPageProps) {
  const [savedConfig, setSavedConfig] = useState<PipelineConfig | null>(liveState?.config ?? null);
  const [draft, setDraft] = useState<PipelineConfig | null>(liveState?.config ?? null);
  const [sources, setSources] = useState<VideoSourceItem[]>([]);
  const [selectedSourceId, setSelectedSourceId] = useState<string>("");
  const [uploadFile, setUploadFile] = useState<File | null>(null);

  const [loading, setLoading] = useState<boolean>(draft === null);
  const [saving, setSaving] = useState<boolean>(false);
  const [showCctv, setShowCctv] = useState<boolean>(false);
  const [uploading, setUploading] = useState<boolean>(false);
  const [startingSource, setStartingSource] = useState<boolean>(false);

  const [feedback, setFeedback] = useState<{ kind: "success" | "error"; text: string } | null>(null);

  useEffect(() => {
    let active = true;
    const loadAll = async () => {
      setLoading(true);
      try {
        const [cfg, srcList] = await Promise.all([api.getConfig(), api.listSources()]);
        if (!active) return;
        setSavedConfig(cfg);
        setDraft(cfg);
        setSources(srcList);
        setSelectedSourceId((prev) => {
          if (prev && srcList.some((s) => s.id === prev)) return prev;
          if (liveState?.source_label) {
            const runningMatch = srcList.find((s) => s.source === liveState.source_label);
            if (runningMatch) return runningMatch.id;
          }
          const preferred = srcList.find((s) => s.source === "sample_video.mp4") ?? srcList[0];
          return preferred ? preferred.id : "";
        });
      } catch (err) {
        if (active) {
          setFeedback({
            kind: "error",
            text: err instanceof Error ? err.message : "Failed to load pipeline configuration.",
          });
        }
      } finally {
        if (active) setLoading(false);
      }
    };
    void loadAll();
    return () => {
      active = false;
    };
  }, [liveState?.source_label]);

  const isDirty = useMemo(() => {
    if (!draft || !savedConfig) return false;
    return JSON.stringify(draft) !== JSON.stringify(savedConfig);
  }, [draft, savedConfig]);

  const selectedSource = sources.find((s) => s.id === selectedSourceId) ?? null;
  const thresholdGapInvalid =
    draft !== null && draft.analysis.medium_threshold >= draft.analysis.high_threshold;
  const zoneInvalid =
    draft !== null &&
    (draft.counting_zone.x2 - draft.counting_zone.x1 < 0.03 - 1e-9 ||
      draft.counting_zone.y2 - draft.counting_zone.y1 < 0.03 - 1e-9);
  const hasValidationError = thresholdGapInvalid || zoneInvalid;

  const handleSaveConfig = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!draft) return;
    if (thresholdGapInvalid) {
      setFeedback({
        kind: "error",
        text: "Moderate threshold must be lower than Congested threshold.",
      });
      return;
    }
    if (zoneInvalid) {
      setFeedback({
        kind: "error",
        text: "Scan box width and height must each be at least 0.03 (X2 > X1 and Y2 > Y1).",
      });
      return;
    }
    setSaving(true);
    setFeedback(null);
    try {
      const updated = await api.updateConfig(draft);
      setSavedConfig(updated);
      setDraft(updated);
      try {
        const current = await api.getCurrentSession();
        onStateUpdate(current);
      } catch {
        // WebSocket will refresh state on next tick.
      }
      setFeedback({
        kind: "success",
        text: "Settings saved and applied immediately to the monitoring pipeline.",
      });
    } catch (err) {
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "Could not save configuration.",
      });
    } finally {
      setSaving(false);
    }
  };

  const handleDiscardChanges = () => {
    if (savedConfig) {
      setDraft(savedConfig);
      setFeedback(null);
    }
  };

  const handleResetDefaults = async () => {
    setSaving(true);
    setFeedback(null);
    try {
      const resetCfg = await api.resetConfig();
      setSavedConfig(resetCfg);
      setDraft(resetCfg);
      try {
        const current = await api.getCurrentSession();
        onStateUpdate(current);
      } catch {
        // WebSocket will refresh state on next tick.
      }
      setFeedback({
        kind: "success",
        text: "All settings restored to factory defaults.",
      });
    } catch (err) {
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "Failed to reset defaults.",
      });
    } finally {
      setSaving(false);
    }
  };

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!uploadFile) {
      setFeedback({ kind: "error", text: "Choose a local video file before clicking Upload." });
      return;
    }
    setUploading(true);
    setFeedback(null);
    try {
      const res = await api.uploadVideo(uploadFile);
      const updatedSources = await api.listSources();
      setSources(updatedSources);
      setSelectedSourceId(`upload:${res.filename}`);
      setUploadFile(null);
      setFeedback({
        kind: "success",
        text: `Uploaded ${res.filename} (${res.metadata.width}x${res.metadata.height} @ ${res.metadata.fps.toFixed(1)} FPS). Preview loaded below.`,
      });
    } catch (err) {
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "Video upload failed.",
      });
    } finally {
      setUploading(false);
    }
  };

  const refreshSources = async (selectId?: string) => {
    const updated = await api.listSources();
    setSources(updated);
    if (selectId) setSelectedSourceId(selectId);
  };

  const handleStartCctv = async (source: string, name: string) => {
    if (isDirty && draft && !thresholdGapInvalid) {
      const updated = await api.updateConfig(draft);
      setSavedConfig(updated);
      setDraft(updated);
    }
    const next = await api.startSession({
      source,
      source_type: "cctv",
      name,
      loop_file: false,
      realtime_pace: true,
    });
    await refreshSources();
    onStateUpdate(next);
    onGoToLive();
  };

  const handleStartSelected = async () => {
    if (!selectedSource) return;
    setStartingSource(true);
    setFeedback(null);
    try {
      if (isDirty && draft && !thresholdGapInvalid) {
        const updated = await api.updateConfig(draft);
        setSavedConfig(updated);
        setDraft(updated);
      }
      const next = await api.startSession({
        source: selectedSource.source,
        source_type: selectedSource.source_type,
        loop_file: selectedSource.source_type !== "webcam" && selectedSource.source_type !== "cctv",
        realtime_pace: true,
      });
      onStateUpdate(next);
      onGoToLive();
    } catch (err) {
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "Failed to start selected video source.",
      });
    } finally {
      setStartingSource(false);
    }
  };

  if (loading || !draft) {
    return (
      <div className="flex flex-col gap-5">
        <h1 className="text-2xl font-bold m-0">Monitoring Settings</h1>
        {feedback?.kind === "error" ? (
          <StateBanner variant="error" title="Settings unavailable" description={feedback.text} />
        ) : (
          <StateBanner
            variant="loading"
            title="Loading monitoring settings"
            description="Fetching detector parameters, road zone geometry, and video sources."
          />
        )}
      </div>
    );
  }

  const medPct = Math.max(0, Math.min(100, draft.analysis.medium_threshold));
  const highPct = Math.max(medPct, Math.min(100, draft.analysis.high_threshold));

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-bold m-0">Monitoring Settings</h1>
        <p className="text-sm sm:text-base m-0 mt-1" style={{ color: "var(--text-secondary)" }}>
          Select a video source to preview the road, place the scan box and ROI zone visually, and tune detection sensitivity.
        </p>
      </div>

      {feedback ? (
        <StateBanner
          variant={feedback.kind}
          title={feedback.kind === "error" ? "Could not apply setting" : "Settings updated"}
          description={feedback.text}
          action={
            <button type="button" onClick={() => setFeedback(null)} className="btn-secondary">
              Dismiss
            </button>
          }
        />
      ) : null}

      {/* Step 1: Choose or upload video source */}
      <section className="panel-surface p-5 flex flex-col gap-4">
        <div>
          <h2 className="text-lg font-semibold m-0">1. Video Source &amp; Upload</h2>
          <p className="text-sm m-0 mt-1" style={{ color: "var(--text-secondary)" }}>
            Picking a video here also updates the road preview canvas below so you can place the scan box before starting.
          </p>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <div className="flex flex-col gap-3">
            <div>
              <label htmlFor="settings-source-select" className="block text-sm font-semibold mb-1.5">
                Preview &amp; Target Video Source
              </label>
              <select
                id="settings-source-select"
                className="control-input"
                value={selectedSourceId}
                onChange={(e) => setSelectedSourceId(e.target.value)}
              >
                {sources.map((src) => (
                  <option key={src.id} value={src.id}>
                    {formatSourceOptionLabel(src)}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex flex-wrap gap-2.5">
              <button
                type="button"
                onClick={() => setShowCctv((v) => !v)}
                aria-expanded={showCctv}
                aria-controls="settings-cctv-region"
                className="btn-secondary"
              >
                <LiveCameraIcon />
                <span>{showCctv ? "Hide CCTV" : "Connect CCTV"}</span>
              </button>
              <button
                type="button"
                onClick={handleStartSelected}
                disabled={startingSource || !selectedSourceId || hasValidationError}
                className="btn-primary"
              >
                <PlayIcon />
                <span>
                  {startingSource
                    ? "Starting..."
                    : isDirty
                      ? "Save Settings & Start Monitoring"
                      : "Start Monitoring This Source"}
                </span>
              </button>
            </div>
          </div>

          <form onSubmit={handleUpload} className="flex flex-col gap-3">
            <div>
              <label htmlFor="video-upload-input" className="block text-sm font-semibold mb-1.5">
                Upload New Traffic Video (.mp4, .mov, .avi, .mkv, .webm)
              </label>
              <input
                id="video-upload-input"
                type="file"
                accept=".mp4,.avi,.mov,.mkv,.webm,video/*"
                onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)}
                className="control-input"
              />
            </div>
            <div>
              <button type="submit" disabled={uploading || !uploadFile} className="btn-secondary">
                <UploadIcon />
                <span>{uploading ? "Uploading & Checking Video..." : "Upload Video File"}</span>
              </button>
            </div>
          </form>
        </div>
      </section>

      {showCctv ? (
        <div id="settings-cctv-region">
          <CctvConnectPanel
            sources={sources}
            disabled={startingSource}
            onSourcesChanged={refreshSources}
            onStartLive={handleStartCctv}
            onClose={() => setShowCctv(false)}
          />
        </div>
      ) : null}

      {/* Step 2 & 3: Main configuration form */}
      <form onSubmit={handleSaveConfig} noValidate className="flex flex-col gap-6">
        <section className="panel-surface p-5 flex flex-col gap-4">
          <div>
            <h2 className="text-lg font-semibold m-0">2. Scan Box &amp; Monitored Road Zone (ROI)</h2>
            <p className="text-sm m-0 mt-1" style={{ color: "var(--text-secondary)" }}>
              Each vehicle is counted once when it enters the amber scan box, and traffic density is measured strictly inside the green polygon zone.
            </p>
          </div>

          <GeometryEditor
            countingZone={draft.counting_zone}
            roi={draft.roi}
            previewSource={selectedSource}
            frameSeq={liveState?.frame_seq ?? 0}
            onChangeZone={(counting_zone) => setDraft({ ...draft, counting_zone })}
            onChangeRoi={(roi) => setDraft({ ...draft, roi })}
          />
        </section>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {/* Essential Detector Settings */}
          <section className="panel-surface p-5 flex flex-col gap-4">
            <div>
              <h2 className="text-lg font-semibold m-0">3. Vehicle Detection</h2>
              <p className="text-sm m-0 mt-1" style={{ color: "var(--text-secondary)" }}>
                Choose between maximum speed or higher sensitivity for distant vehicles.
              </p>
            </div>

            <div>
              <label htmlFor="cfg-model" className="block text-sm font-semibold mb-1.5">
                YOLOv8 Model Preset
              </label>
              <select
                id="cfg-model"
                className="control-input"
                value={draft.detection.model_name}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    detection: { ...draft.detection, model_name: e.target.value as ModelPreset },
                  })
                }
              >
                <option value="yolov8n">YOLOv8n (Fastest, recommended for most laptops)</option>
                <option value="yolov8s">YOLOv8s (Better accuracy for distant trucks &amp; buses)</option>
              </select>
            </div>

            <div>
              <div className="flex items-center justify-between text-sm mb-1">
                <label htmlFor="cfg-conf" className="font-semibold">
                  Detection Confidence Threshold
                </label>
                <span className="font-mono-num font-bold text-base">
                  {Math.round(draft.detection.conf_threshold * 100)}% ({draft.detection.conf_threshold.toFixed(2)})
                </span>
              </div>
              <input
                id="cfg-conf"
                type="range"
                min="0.05"
                max="0.95"
                step="0.01"
                value={draft.detection.conf_threshold}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    detection: {
                      ...draft.detection,
                      conf_threshold: Number(e.target.value),
                    },
                  })
                }
                className="w-full min-h-[44px]"
              />
              <div
                className="flex justify-between text-xs"
                style={{ color: "var(--text-secondary)" }}
              >
                <span>Lower (detects more distant vehicles)</span>
                <span>Higher (fewer false detections)</span>
              </div>
            </div>
          </section>

          {/* Essential Density & Traffic Condition Thresholds */}
          <section className="panel-surface p-5 flex flex-col gap-4">
            <div>
              <h2 className="text-lg font-semibold m-0">4. Traffic Condition Thresholds</h2>
              <p className="text-sm m-0 mt-1" style={{ color: "var(--text-secondary)" }}>
                Set how many vehicles fill the road zone and when traffic becomes Moderate or Congested.
              </p>
            </div>

            <div>
              <label htmlFor="cfg-cap" className="block text-sm font-semibold mb-1">
                Road Zone Capacity (vehicles)
              </label>
              <p className="text-xs m-0 mb-2" style={{ color: "var(--text-secondary)" }}>
                Approximate number of vehicles inside the green ROI zone when lanes feel full.
              </p>
              <input
                id="cfg-cap"
                type="number"
                min={1}
                max={200}
                className="control-input font-mono-num"
                value={draft.roi.capacity_vehicles}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    roi: { ...draft.roi, capacity_vehicles: Number(e.target.value) || 1 },
                  })
                }
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label htmlFor="cfg-med" className="block text-sm font-semibold mb-1.5">
                  Moderate starts at (0-100)
                </label>
                <input
                  id="cfg-med"
                  type="number"
                  step="1"
                  min={5}
                  max={95}
                  aria-invalid={thresholdGapInvalid}
                  className="control-input font-mono-num"
                  value={draft.analysis.medium_threshold}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      analysis: { ...draft.analysis, medium_threshold: Number(e.target.value) },
                    })
                  }
                />
              </div>

              <div>
                <label htmlFor="cfg-high" className="block text-sm font-semibold mb-1.5">
                  Congested starts at (0-100)
                </label>
                <input
                  id="cfg-high"
                  type="number"
                  step="1"
                  min={10}
                  max={100}
                  aria-invalid={thresholdGapInvalid}
                  className="control-input font-mono-num"
                  value={draft.analysis.high_threshold}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      analysis: { ...draft.analysis, high_threshold: Number(e.target.value) },
                    })
                  }
                />
              </div>
            </div>

            {thresholdGapInvalid ? (
              <p className="text-sm font-medium m-0" role="alert" style={{ color: "var(--state-congested-text)" }}>
                Moderate threshold must be strictly lower than Congested threshold.
              </p>
            ) : (
              <div>
                <div className="h-3 w-full rounded-[3px] overflow-hidden flex">
                  <div
                    style={{
                      width: `${medPct}%`,
                      backgroundColor: "var(--state-smooth-bar)",
                    }}
                  />
                  <div
                    style={{
                      width: `${highPct - medPct}%`,
                      backgroundColor: "var(--state-moderate-bar)",
                    }}
                  />
                  <div
                    style={{
                      width: `${100 - highPct}%`,
                      backgroundColor: "var(--state-congested-bar)",
                    }}
                  />
                </div>
                <div
                  className="flex justify-between text-xs mt-1.5 font-mono-num"
                  style={{ color: "var(--text-secondary)" }}
                >
                  <span>Smooth: 0-{medPct}</span>
                  <span>Moderate: {medPct}-{highPct}</span>
                  <span>Congested: {highPct}-100</span>
                </div>
              </div>
            )}
          </section>
        </div>

        {/* Advanced algorithm parameters cleanly tucked into an expandable section */}
        <details className="panel-surface p-5">
          <summary className="text-base font-semibold select-none">
            Advanced Performance &amp; Smoothing Parameters
          </summary>
          <p className="text-sm m-0 mt-1 mb-4" style={{ color: "var(--text-secondary)" }}>
            Optional low-level controls for laptop CPU optimization and temporal smoothing math.
          </p>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            <div>
              <label htmlFor="cfg-imgsz" className="block text-sm font-medium mb-1.5">
                Inference Resolution
              </label>
              <select
                id="cfg-imgsz"
                className="control-input font-mono-num"
                value={draft.detection.imgsz}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    detection: {
                      ...draft.detection,
                      imgsz: Number(e.target.value) as 320 | 480 | 640 | 960,
                    },
                  })
                }
              >
                <option value={320}>320 px (Fastest CPU)</option>
                <option value={480}>480 px (Balanced CPU)</option>
                <option value={640}>640 px (Default)</option>
                <option value={960}>960 px (High detail)</option>
              </select>
            </div>

            <div>
              <label htmlFor="cfg-stride" className="block text-sm font-medium mb-1.5">
                Frame Stride (1 = every frame)
              </label>
              <input
                id="cfg-stride"
                type="number"
                min={1}
                max={10}
                className="control-input font-mono-num"
                value={draft.detection.frame_stride}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    detection: {
                      ...draft.detection,
                      frame_stride: Math.max(1, Math.min(10, Number(e.target.value) || 1)),
                    },
                  })
                }
              />
            </div>

            <div>
              <label htmlFor="cfg-trail" className="block text-sm font-medium mb-1.5">
                Trajectory Trail Length (frames)
              </label>
              <input
                id="cfg-trail"
                type="number"
                min={2}
                max={120}
                className="control-input font-mono-num"
                value={draft.max_trajectory_length}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    max_trajectory_length: Math.max(2, Math.min(120, Number(e.target.value) || 30)),
                  })
                }
              />
            </div>

            <div>
              <label htmlFor="cfg-sat" className="block text-sm font-medium mb-1.5">
                Saturation Area Ratio (0.05-1.0)
              </label>
              <input
                id="cfg-sat"
                type="number"
                step="0.05"
                min={0.05}
                max={1.0}
                className="control-input font-mono-num"
                value={draft.roi.saturation_occupancy}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    roi: { ...draft.roi, saturation_occupancy: Number(e.target.value) || 0.45 },
                  })
                }
              />
            </div>

            <div>
              <label htmlFor="cfg-ema" className="block text-sm font-medium mb-1.5">
                EMA Smoothing Factor (0.01-1.0)
              </label>
              <input
                id="cfg-ema"
                type="number"
                step="0.05"
                min={0.01}
                max={1.0}
                className="control-input font-mono-num"
                value={draft.analysis.ema_alpha}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    analysis: { ...draft.analysis, ema_alpha: Number(e.target.value) },
                  })
                }
              />
            </div>

            <div>
              <label htmlFor="cfg-hyst" className="block text-sm font-medium mb-1.5">
                Hysteresis Margin (points)
              </label>
              <input
                id="cfg-hyst"
                type="number"
                step="0.5"
                min={0}
                max={20}
                className="control-input font-mono-num"
                value={draft.analysis.hysteresis}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    analysis: { ...draft.analysis, hysteresis: Number(e.target.value) },
                  })
                }
              />
            </div>
          </div>

          <label className="inline-flex items-center gap-2.5 mt-4 min-h-[44px] text-sm font-medium">
            <input
              type="checkbox"
              checked={draft.analysis.enable_speed_congestion_boost}
              onChange={(e) =>
                setDraft({
                  ...draft,
                  analysis: {
                    ...draft.analysis,
                    enable_speed_congestion_boost: e.target.checked,
                  },
                })
              }
              className="w-4 h-4"
            />
            <span>Add congestion boost when 4+ vehicles inside the ROI are nearly stopped</span>
          </label>
        </details>

        {/* Sticky action bar so users never miss saving */}
        <div
          className="sticky bottom-16 sm:bottom-4 z-30 panel-surface p-4 flex flex-wrap items-center justify-between gap-3"
          style={{
            borderColor: isDirty ? "var(--accent-bg)" : "var(--border-subtle)",
          }}
        >
          <span
            className="text-sm font-medium"
            style={{
              color:
                feedback?.kind === "error"
                  ? "var(--state-congested-text)"
                  : isDirty
                    ? "var(--accent-text)"
                    : feedback?.kind === "success"
                      ? "var(--state-smooth-text)"
                      : "var(--text-secondary)",
            }}
          >
            {feedback?.kind === "error"
              ? feedback.text
              : isDirty
                ? "You have unsaved setting changes."
                : feedback?.kind === "success"
                  ? feedback.text
                  : "All settings are up to date with the running pipeline."}
          </span>

          <div className="flex flex-wrap items-center gap-2.5">
            {isDirty ? (
              <button
                type="button"
                onClick={handleDiscardChanges}
                disabled={saving}
                className="btn-secondary"
              >
                Discard Changes
              </button>
            ) : null}
            <button
              type="button"
              onClick={handleResetDefaults}
              disabled={saving}
              className="btn-secondary"
            >
              <ResetIcon />
              <span>Reset Defaults</span>
            </button>
            <button
              type="submit"
              disabled={saving || hasValidationError}
              className="btn-primary"
            >
              <span>{saving ? "Saving..." : "Save & Apply Settings"}</span>
            </button>
          </div>
        </div>
      </form>
    </div>
  );
}
