import { useEffect, useRef, useState } from "react";
import { getLatestFrameUrl, getSourcePreviewUrl } from "../api/client";
import type { CountingLineConfig, ROIConfig, VideoSourceItem } from "../types/traffic";

interface GeometryEditorProps {
  countingLine: CountingLineConfig;
  roi: ROIConfig;
  previewSource: VideoSourceItem | null;
  frameSeq: number;
  onChangeLine: (next: CountingLineConfig) => void;
  onChangeRoi: (next: ROIConfig) => void;
}

type DragTarget =
  | { kind: "line"; end: "p1" | "p2" }
  | { kind: "roi"; index: number };

const VB_W = 1000;
const VB_H = 562.5;

function clamp01(val: number): number {
  return Math.round(Math.max(0, Math.min(1, val)) * 1000) / 1000;
}

export function GeometryEditor({
  countingLine,
  roi,
  previewSource,
  frameSeq,
  onChangeLine,
  onChangeRoi,
}: GeometryEditorProps) {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [dragTarget, setDragTarget] = useState<DragTarget | null>(null);
  const [previewFailed, setPreviewFailed] = useState<boolean>(false);

  const previewUrl =
    previewSource && previewSource.source_type !== "webcam"
      ? getSourcePreviewUrl(previewSource.source, previewSource.source_type)
      : frameSeq > 0
        ? getLatestFrameUrl(frameSeq)
        : null;

  useEffect(() => {
    setPreviewFailed(false);
  }, [previewUrl]);

  const clientToNorm = (clientX: number, clientY: number): [number, number] | null => {
    const svg = svgRef.current;
    if (!svg) return null;
    const rect = svg.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return null;
    const nx = clamp01((clientX - rect.left) / rect.width);
    const ny = clamp01((clientY - rect.top) / rect.height);
    return [nx, ny];
  };

  const handlePointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    if (!dragTarget) return;
    const pt = clientToNorm(e.clientX, e.clientY);
    if (!pt) return;

    if (dragTarget.kind === "line") {
      onChangeLine({
        ...countingLine,
        [dragTarget.end]: pt,
      });
    } else {
      const nextPoly = roi.polygon.map((existing, idx) =>
        idx === dragTarget.index ? pt : existing
      );
      onChangeRoi({
        ...roi,
        polygon: nextPoly,
      });
    }
  };

  const handlePointerUp = () => {
    setDragTarget(null);
  };

  const handleLineNumberChange = (end: "p1" | "p2", axis: 0 | 1, raw: string) => {
    const num = Number(raw);
    if (Number.isNaN(num)) return;
    const updated: [number, number] = [...countingLine[end]] as [number, number];
    updated[axis] = clamp01(num);
    onChangeLine({ ...countingLine, [end]: updated });
  };

  const handleRoiNumberChange = (index: number, axis: 0 | 1, raw: string) => {
    const num = Number(raw);
    if (Number.isNaN(num)) return;
    const nextPoly = roi.polygon.map((vertex, idx) => {
      if (idx !== index) return vertex;
      const copy: [number, number] = [vertex[0], vertex[1]];
      copy[axis] = clamp01(num);
      return copy;
    });
    onChangeRoi({ ...roi, polygon: nextPoly });
  };

  const handleAddVertex = () => {
    if (roi.polygon.length >= 8) return;
    const last = roi.polygon[roi.polygon.length - 1];
    const first = roi.polygon[0];
    const mid: [number, number] = [
      clamp01((last[0] + first[0]) / 2),
      clamp01((last[1] + first[1]) / 2),
    ];
    onChangeRoi({ ...roi, polygon: [...roi.polygon, mid] });
  };

  const handleRemoveVertex = (index: number) => {
    if (roi.polygon.length <= 3) return;
    onChangeRoi({
      ...roi,
      polygon: roi.polygon.filter((_, idx) => idx !== index),
    });
  };

  const applyPreset = (preset: "trapezoid" | "center_lanes" | "full_frame" | "center_line") => {
    if (preset === "trapezoid") {
      onChangeRoi({
        ...roi,
        polygon: [
          [0.08, 0.36],
          [0.92, 0.36],
          [0.98, 0.92],
          [0.02, 0.92],
        ],
      });
    } else if (preset === "center_lanes") {
      onChangeRoi({
        ...roi,
        polygon: [
          [0.24, 0.36],
          [0.74, 0.36],
          [0.92, 0.94],
          [0.06, 0.94],
        ],
      });
    } else if (preset === "full_frame") {
      onChangeRoi({
        ...roi,
        polygon: [
          [0.03, 0.06],
          [0.97, 0.06],
          [0.97, 0.95],
          [0.03, 0.95],
        ],
      });
    } else if (preset === "center_line") {
      onChangeLine({
        ...countingLine,
        p1: [0.08, 0.64],
        p2: [0.92, 0.64],
      });
    }
  };

  const p1x = countingLine.p1[0] * VB_W;
  const p1y = countingLine.p1[1] * VB_H;
  const p2x = countingLine.p2[0] * VB_W;
  const p2y = countingLine.p2[1] * VB_H;
  const lx = p2x - p1x;
  const ly = p2y - p1y;
  const len = Math.hypot(lx, ly) || 1;
  const sign = countingLine.invert_direction ? -1 : 1;
  const nx = (-ly / len) * sign;
  const ny = (lx / len) * sign;
  const midX = (p1x + p2x) / 2;
  const midY = (p1y + p2y) / 2;

  const roiPointsStr = roi.polygon
    .map(([x, y]) => `${(x * VB_W).toFixed(1)},${(y * VB_H).toFixed(1)}`)
    .join(" ");

  return (
    <div className="flex flex-col gap-4">
      {/* Quick 1-click presets & polarity toggle */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-medium mr-1" style={{ color: "var(--text-secondary)" }}>
            Quick Presets:
          </span>
          <button
            type="button"
            onClick={() => applyPreset("trapezoid")}
            className="btn-secondary text-sm px-3"
          >
            Road Trapezoid
          </button>
          <button
            type="button"
            onClick={() => applyPreset("center_lanes")}
            className="btn-secondary text-sm px-3"
          >
            Center Lanes Only
          </button>
          <button
            type="button"
            onClick={() => applyPreset("full_frame")}
            className="btn-secondary text-sm px-3"
          >
            Full Frame
          </button>
          <button
            type="button"
            onClick={() => applyPreset("center_line")}
            className="btn-secondary text-sm px-3"
          >
            Reset Line Position
          </button>
        </div>

        <label className="inline-flex items-center gap-2.5 min-h-[44px] text-sm font-medium">
          <input
            type="checkbox"
            checked={countingLine.invert_direction}
            onChange={(e) =>
              onChangeLine({ ...countingLine, invert_direction: e.target.checked })
            }
            className="w-4 h-4"
          />
          <span>Swap IN / OUT direction</span>
        </label>
      </div>

      {/* Interactive preview stage */}
      <div
        className="relative w-full aspect-video rounded-[6px] overflow-hidden select-none"
        style={{ backgroundColor: "#0A0D10", border: "1px solid var(--border-control)" }}
      >
        {previewUrl && !previewFailed ? (
          <img
            src={previewUrl}
            alt="Clean video frame preview for placing the virtual counting line and monitoring ROI polygon"
            width={1280}
            height={720}
            onError={() => setPreviewFailed(true)}
            className="absolute inset-0 w-full h-full object-contain pointer-events-none opacity-90"
          />
        ) : null}

        <svg
          ref={svgRef}
          viewBox={`0 0 ${VB_W} ${VB_H}`}
          className="absolute inset-0 w-full h-full touch-none"
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerLeave={handlePointerUp}
          role="img"
          aria-label="Interactive editor for virtual counting line and monitoring ROI polygon"
        >
          {!previewUrl || previewFailed ? (
            <g stroke="#2C3640" strokeWidth="1">
              <line x1={VB_W * 0.5} y1={0} x2={VB_W * 0.5} y2={VB_H} strokeDasharray="6 6" />
              <line x1={0} y1={VB_H * 0.5} x2={VB_W} y2={VB_H * 0.5} strokeDasharray="6 6" />
            </g>
          ) : null}

          <polygon
            points={roiPointsStr}
            fill="rgba(74, 222, 128, 0.18)"
            stroke="#4ADE80"
            strokeWidth="2.75"
          />

          <line
            x1={p1x}
            y1={p1y}
            x2={p2x}
            y2={p2y}
            stroke="#F0AD3C"
            strokeWidth="4"
          />

          <text
            x={Math.max(36, Math.min(VB_W - 44, midX + nx * 30))}
            y={Math.max(26, Math.min(VB_H - 14, midY + ny * 30))}
            fill="#4ADE80"
            fontSize="17"
            fontWeight="700"
            textAnchor="middle"
          >
            IN
          </text>
          <text
            x={Math.max(36, Math.min(VB_W - 44, midX - nx * 30))}
            y={Math.max(26, Math.min(VB_H - 14, midY - ny * 30))}
            fill="#38BDF8"
            fontSize="17"
            fontWeight="700"
            textAnchor="middle"
          >
            OUT
          </text>

          {roi.polygon.map(([vx, vy], idx) => (
            <g
              key={`roi-${idx}`}
              style={{ cursor: "grab" }}
              onPointerDown={(e) => {
                e.currentTarget.setPointerCapture(e.pointerId);
                setDragTarget({ kind: "roi", index: idx });
              }}
            >
              <circle cx={vx * VB_W} cy={vy * VB_H} r={18} fill="transparent" />
              <circle
                cx={vx * VB_W}
                cy={vy * VB_H}
                r={9}
                fill="#11161B"
                stroke="#4ADE80"
                strokeWidth="2.75"
              />
              <text
                x={vx * VB_W}
                y={vy * VB_H - 14}
                fill="#FFFFFF"
                fontSize="13"
                fontWeight="700"
                textAnchor="middle"
              >
                R{idx + 1}
              </text>
            </g>
          ))}

          {(["p1", "p2"] as const).map((end) => {
            const cx = countingLine[end][0] * VB_W;
            const cy = countingLine[end][1] * VB_H;
            return (
              <g
                key={end}
                style={{ cursor: "grab" }}
                onPointerDown={(e) => {
                  e.currentTarget.setPointerCapture(e.pointerId);
                  setDragTarget({ kind: "line", end });
                }}
              >
                <circle cx={cx} cy={cy} r={20} fill="transparent" />
                <circle
                  cx={cx}
                  cy={cy}
                  r={10}
                  fill="#F0AD3C"
                  stroke="#11161B"
                  strokeWidth="2.75"
                />
                <text
                  x={cx}
                  y={cy - 15}
                  fill="#F0AD3C"
                  fontSize="14"
                  fontWeight="700"
                  textAnchor="middle"
                >
                  {end.toUpperCase()}
                </text>
              </g>
            );
          })}
        </svg>
      </div>

      <p className="text-sm m-0" style={{ color: "var(--text-secondary)" }}>
        Drag the <strong style={{ color: "var(--accent-text)" }}>amber circles (P1, P2)</strong> to place the counting line across the road, and drag the <strong style={{ color: "var(--state-smooth-text)" }}>green corners (R1..R{roi.polygon.length})</strong> to outline the monitored road zone.
      </p>

      {/* Collapsible accessible numeric inputs (WCAG 2.5.7 keyboard alternative without visual clutter) */}
      <details
        className="rounded-[6px] p-3.5"
        style={{ backgroundColor: "var(--bg-elevated)", border: "1px solid var(--border-subtle)" }}
      >
        <summary className="text-sm font-semibold select-none py-1">
          Fine-tune exact X / Y coordinates manually (Keyboard accessible)
        </summary>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mt-4">
          <fieldset
            className="p-3.5 rounded-[4px] m-0"
            style={{ border: "1px solid var(--border-subtle)", backgroundColor: "var(--bg-panel)" }}
          >
            <legend className="text-sm font-semibold px-1">Counting Line (0.00 to 1.00)</legend>
            <div className="grid grid-cols-2 gap-3 mt-2">
              <div>
                <label htmlFor="line-p1-x" className="block text-sm mb-1">
                  P1 Horizontal (X)
                </label>
                <input
                  id="line-p1-x"
                  type="number"
                  step="0.01"
                  min="0"
                  max="1"
                  className="control-input font-mono-num"
                  value={countingLine.p1[0]}
                  onChange={(e) => handleLineNumberChange("p1", 0, e.target.value)}
                />
              </div>
              <div>
                <label htmlFor="line-p1-y" className="block text-sm mb-1">
                  P1 Vertical (Y)
                </label>
                <input
                  id="line-p1-y"
                  type="number"
                  step="0.01"
                  min="0"
                  max="1"
                  className="control-input font-mono-num"
                  value={countingLine.p1[1]}
                  onChange={(e) => handleLineNumberChange("p1", 1, e.target.value)}
                />
              </div>
              <div>
                <label htmlFor="line-p2-x" className="block text-sm mb-1">
                  P2 Horizontal (X)
                </label>
                <input
                  id="line-p2-x"
                  type="number"
                  step="0.01"
                  min="0"
                  max="1"
                  className="control-input font-mono-num"
                  value={countingLine.p2[0]}
                  onChange={(e) => handleLineNumberChange("p2", 0, e.target.value)}
                />
              </div>
              <div>
                <label htmlFor="line-p2-y" className="block text-sm mb-1">
                  P2 Vertical (Y)
                </label>
                <input
                  id="line-p2-y"
                  type="number"
                  step="0.01"
                  min="0"
                  max="1"
                  className="control-input font-mono-num"
                  value={countingLine.p2[1]}
                  onChange={(e) => handleLineNumberChange("p2", 1, e.target.value)}
                />
              </div>
            </div>
          </fieldset>

          <fieldset
            className="p-3.5 rounded-[4px] m-0"
            style={{ border: "1px solid var(--border-subtle)", backgroundColor: "var(--bg-panel)" }}
          >
            <legend className="text-sm font-semibold px-1">ROI Polygon Corners</legend>
            <div className="flex flex-col gap-2.5 mt-2">
              {roi.polygon.map(([vx, vy], idx) => (
                <div key={idx} className="grid grid-cols-[36px_1fr_1fr_auto] gap-2 items-center">
                  <span className="text-sm font-mono-num font-semibold">R{idx + 1}</span>
                  <input
                    aria-label={`ROI corner ${idx + 1} X coordinate`}
                    type="number"
                    step="0.01"
                    min="0"
                    max="1"
                    className="control-input font-mono-num"
                    value={vx}
                    onChange={(e) => handleRoiNumberChange(idx, 0, e.target.value)}
                  />
                  <input
                    aria-label={`ROI corner ${idx + 1} Y coordinate`}
                    type="number"
                    step="0.01"
                    min="0"
                    max="1"
                    className="control-input font-mono-num"
                    value={vy}
                    onChange={(e) => handleRoiNumberChange(idx, 1, e.target.value)}
                  />
                  <button
                    type="button"
                    onClick={() => handleRemoveVertex(idx)}
                    disabled={roi.polygon.length <= 3}
                    aria-label={`Remove ROI corner ${idx + 1}`}
                    className="btn-secondary text-xs px-2.5"
                  >
                    Remove
                  </button>
                </div>
              ))}
            </div>
            <button
              type="button"
              onClick={handleAddVertex}
              disabled={roi.polygon.length >= 8}
              className="btn-secondary text-sm mt-3"
            >
              Add Corner Point
            </button>
          </fieldset>
        </div>
      </details>
    </div>
  );
}
