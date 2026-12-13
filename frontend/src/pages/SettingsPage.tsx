import { useEffect, useState } from "react";
import { api } from "../api/client";
import { GeometryEditor } from "../components/GeometryEditor";
import { PlayIcon, ResetIcon, UploadIcon } from "../components/Icons";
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
  const [draft, setDraft] = useState<PipelineConfig | null>(liveState?.config ?? null);
  const [sources, setSources] = useState<VideoSourceItem[]>([]);
  const [selectedSourceId, setSelectedSourceId] = useState<string>("");
  const [uploadFile, setUploadFile] = useState<File | null>(null);

  const [loading, setLoading] = useState<boolean>(draft === null);
  const [saving, setSaving] = useState<boolean>(false);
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
        setDraft(cfg);
        setSources(srcList);
        setSelectedSourceId((prev) => {
          if (prev && srcList.some((s) => s.id === prev)) return prev;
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
  }, []);

  const handleSaveConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!draft) return;
    setSaving(true);
    setFeedback(null);
    try {
      const updated = await api.updateConfig(draft);
      setDraft(updated);
      try {
        const current = await api.getCurrentSession();
        onStateUpdate(current);
      } catch {
        // WebSocket will refresh state on next tick.
      }
      setFeedback({
        kind: "success",
        text: "Pipeline settings saved and applied to the active worker.",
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

  const handleResetDefaults = async () => {
    setSaving(true);
    setFeedback(null);
    try {
      const resetCfg = await api.resetConfig();
      setDraft(resetCfg);
      try {
        const current = await api.getCurrentSession();
        onStateUpdate(current);
      } catch {
        // WebSocket will refresh state on next tick.
      }
      setFeedback({
        kind: "success",
        text: "Configuration restored to backend defaults.",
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
      setFeedback({ kind: "error", text: "Choose a local video file before uploading." });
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
        text: `Uploaded ${res.filename} (${res.metadata.width}x${res.metadata.height} @ ${res.metadata.fps.toFixed(1)} FPS). Ready to start monitoring.`,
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

  const handleStartSelected = async () => {
    const chosen = sources.find((s) => s.id === selectedSourceId);
    if (!chosen) return;
    setStartingSource(true);
    setFeedback(null);
    try {
      const next = await api.startSession({
        source: chosen.source,
        source_type: chosen.source_type,
        loop_file: chosen.source_type !== "webcam",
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
        <h1 className="text-xl sm:text-2xl font-semibold m-0">Pipeline Settings</h1>
        {feedback?.kind === "error" ? (
          <StateBanner variant="error" title="Settings unavailable" description={feedback.text} />
        ) : (
          <StateBanner
            variant="loading"
            title="Loading pipeline configuration"
            description="Fetching detector parameters, ROI geometry, and available video sources from the backend."
          />
        )}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-5">
      <div>
        <h1 className="text-xl sm:text-2xl font-semibold m-0">Pipeline Settings</h1>
        <p className="text-sm m-0 mt-1" style={{ color: "var(--text-secondary)" }}>
          Configure video sources, YOLO detection parameters, virtual counting line placement, ROI polygon, and traffic thresholds.
        </p>
      </div>

      {feedback ? (
        <StateBanner
          variant={feedback.kind === "error" ? "error" : "empty"}
          title={feedback.kind === "error" ? "Action failed" : "Updated"}
          description={feedback.text}
          action={
            <button type="button" onClick={() => setFeedback(null)} className="btn-secondary">
              Dismiss
            </button>
          }
        />
      ) : null}

      {/* Video source selection & upload */}
      <section className="panel-surface p-4 flex flex-col gap-4">
        <div>
          <h2 className="text-base font-semibold m-0">Video Source &amp; Upload</h2>
          <p className="text-xs m-0 mt-0.5" style={{ color: "var(--text-secondary)" }}>
            Select a sample clip, uploaded recording, or local webcam, or upload a new traffic video (.mp4, .avi, .mov, .mkv, .webm).
          </p>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="flex flex-col gap-3">
            <div>
              <label htmlFor="settings-source-select" className="block text-xs font-medium mb-1.5">
                Available Video Sources
              </label>
              <select
                id="settings-source-select"
                className="control-input"
                value={selectedSourceId}
                onChange={(e) => setSelectedSourceId(e.target.value)}
              >
                {sources.map((src) => (
                  <option key={src.id} value={src.id}>
                    [{src.source_type}] {src.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <button
                type="button"
                onClick={handleStartSelected}
                disabled={startingSource || !selectedSourceId}
                className="btn-primary"
              >
                <PlayIcon />
                <span>{startingSource ? "Starting..." : "Start Source on Live Monitor"}</span>
              </button>
            </div>
          </div>

          <form onSubmit={handleUpload} className="flex flex-col gap-3">
            <div>
              <label htmlFor="video-upload-input" className="block text-xs font-medium mb-1.5">
                Upload Traffic Video File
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
                <span>{uploading ? "Uploading & Validating..." : "Upload Video"}</span>
              </button>
            </div>
          </form>
        </div>
      </section>

      {/* Main configuration form */}
      <form onSubmit={handleSaveConfig} className="flex flex-col gap-5">
        <section className="panel-surface p-4 flex flex-col gap-4">
          <div>
            <h2 className="text-base font-semibold m-0">Virtual Counting Line &amp; Monitoring ROI</h2>
            <p className="text-xs m-0 mt-0.5" style={{ color: "var(--text-secondary)" }}>
              Coordinates are normalized to [0.00, 1.00] so geometry adapts automatically to any video resolution.
            </p>
          </div>

          <GeometryEditor
            countingLine={draft.counting_line}
            roi={draft.roi}
            frameSeq={liveState?.frame_seq ?? 0}
            onChangeLine={(counting_line) => setDraft({ ...draft, counting_line })}
            onChangeRoi={(roi) => setDraft({ ...draft, roi })}
          />
        </section>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          {/* Detector parameters */}
          <section className="panel-surface p-4 flex flex-col gap-4">
            <h2 className="text-base font-semibold m-0">YOLOv8 Detection &amp; Performance</h2>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label htmlFor="cfg-model" className="block text-xs font-medium mb-1.5">
                  Model Preset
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
                  <option value="yolov8n">yolov8n (Fastest / Default)</option>
                  <option value="yolov8s">yolov8s (Higher Recall)</option>
                </select>
              </div>

              <div>
                <label htmlFor="cfg-imgsz" className="block text-xs font-medium mb-1.5">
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
                  <option value={320}>320 px</option>
                  <option value={480}>480 px</option>
                  <option value={640}>640 px (Default)</option>
                  <option value={960}>960 px</option>
                </select>
              </div>
            </div>

            <div>
              <div className="flex items-center justify-between text-xs mb-1.5">
                <label htmlFor="cfg-conf" className="font-medium">
                  Confidence Threshold
                </label>
                <span className="font-mono-num font-semibold">
                  {draft.detection.conf_threshold.toFixed(2)}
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
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label htmlFor="cfg-stride" className="block text-xs font-medium mb-1.5">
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
                <label htmlFor="cfg-trail" className="block text-xs font-medium mb-1.5">
                  Trajectory History (frames)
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
            </div>
          </section>

          {/* Traffic density & condition thresholds */}
          <section className="panel-surface p-4 flex flex-col gap-4">
            <h2 className="text-base font-semibold m-0">Density &amp; Condition Classification</h2>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label htmlFor="cfg-cap" className="block text-xs font-medium mb-1.5">
                  ROI Capacity (vehicles)
                </label>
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

              <div>
                <label htmlFor="cfg-sat" className="block text-xs font-medium mb-1.5">
                  Saturation Occupancy (0.05-1.0)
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
                <label htmlFor="cfg-med" className="block text-xs font-medium mb-1.5">
                  Medium / Moderate Threshold
                </label>
                <input
                  id="cfg-med"
                  type="number"
                  step="1"
                  min={5}
                  max={95}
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
                <label htmlFor="cfg-high" className="block text-xs font-medium mb-1.5">
                  High / Congested Threshold
                </label>
                <input
                  id="cfg-high"
                  type="number"
                  step="1"
                  min={10}
                  max={100}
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

              <div>
                <label htmlFor="cfg-ema" className="block text-xs font-medium mb-1.5">
                  EMA Smoothing Alpha (0.01-1.0)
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
                <label htmlFor="cfg-hyst" className="block text-xs font-medium mb-1.5">
                  Downward Hysteresis Margin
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

            <label className="inline-flex items-center gap-2.5 min-h-[44px] text-sm">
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
              <span>Apply congestion boost when vehicles inside ROI are nearly stationary</span>
            </label>
          </section>
        </div>

        <div className="flex flex-wrap items-center justify-end gap-3">
          <button
            type="button"
            onClick={handleResetDefaults}
            disabled={saving}
            className="btn-secondary"
          >
            <ResetIcon />
            <span>Reset Defaults</span>
          </button>
          <button type="submit" disabled={saving} className="btn-primary">
            <span>{saving ? "Applying Settings..." : "Save & Apply Settings"}</span>
          </button>
        </div>
      </form>
    </div>
  );
}
