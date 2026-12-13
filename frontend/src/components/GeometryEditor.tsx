import { useEffect, useRef, useState } from "react";
import { getLatestFrameUrl, getSourcePreviewUrl } from "../api/client";
import type { CountingZoneConfig, ROIConfig, VideoSourceItem } from "../types/traffic";

interface GeometryEditorProps {
  countingZone: CountingZoneConfig;
  roi: ROIConfig;
  previewSource: VideoSourceItem | null;
  frameSeq: number;
  onChangeZone: (next: CountingZoneConfig) => void;
  onChangeRoi: (next: ROIConfig) => void;
}

type Corner = "tl" | "tr" | "bl" | "br";

type DragTarget =
  | { kind: "zone-corner"; corner: Corner }
  | { kind: "zone-move"; start: [number, number]; origin: CountingZoneConfig }
  | { kind: "roi"; index: number };

const MIN_SIDE = 0.03;
const DEFAULT_ZONE = { x1: 0.15, y1: 0.58, x2: 0.85, y2: 0.74 };

function dragCorner(zone: CountingZoneConfig, corner: Corner, pt: [number, number]): CountingZoneConfig {
  let { x1, y1, x2, y2 } = zone;
  if (corner === "tl" || corner === "bl") x1 = Math.min(pt[0], x2 - MIN_SIDE);
  else x2 = Math.max(pt[0], x1 + MIN_SIDE);
  if (corner === "tl" || corner === "tr") y1 = Math.min(pt[1], y2 - MIN_SIDE);
  else y2 = Math.max(pt[1], y1 + MIN_SIDE);
  return { ...zone, x1: clamp01(x1), y1: clamp01(y1), x2: clamp01(x2), y2: clamp01(y2) };
}

function moveZone(origin: CountingZoneConfig, dx: number, dy: number): CountingZoneConfig {
  const w = origin.x2 - origin.x1;
  const h = origin.y2 - origin.y1;
  const x1 = Math.max(0, Math.min(1 - w, origin.x1 + dx));
  const y1 = Math.max(0, Math.min(1 - h, origin.y1 + dy));
  return { ...origin, x1: clamp01(x1), y1: clamp01(y1), x2: clamp01(x1 + w), y2: clamp01(y1 + h) };
}

const VB_W = 1000;
const VB_H = 562.5;

function clamp01(val: number): number {
  return Math.round(Math.max(0, Math.min(1, val)) * 1000) / 1000;
}

export function GeometryEditor({
  countingZone,
  roi,
  previewSource,
  frameSeq,
  onChangeZone,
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

    if (dragTarget.kind === "zone-corner") {
      onChangeZone(dragCorner(countingZone, dragTarget.corner, pt));
    } else if (dragTarget.kind === "zone-move") {
      onChangeZone(moveZone(dragTarget.origin, pt[0] - dragTarget.start[0], pt[1] - dragTarget.start[1]));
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

  const handleZoneNumberChange = (key: "x1" | "y1" | "x2" | "y2", raw: string) => {
    const num = Number(raw);
    if (Number.isNaN(num)) return;
    onChangeZone({ ...countingZone, [key]: clamp01(num) });
  };

  const zoneIsValid =
    countingZone.x2 - countingZone.x1 >= MIN_SIDE - 1e-9 && countingZone.y2 - countingZone.y1 >= MIN_SIDE - 1e-9;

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

  const applyPreset = (preset: "trapezoid" | "center_lanes" | "full_frame" | "reset_box") => {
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
    } else if (preset === "reset_box") {
      onChangeZone({ ...countingZone, ...DEFAULT_ZONE });
    }
  };

  const zx1 = countingZone.x1 * VB_W;
  const zy1 = countingZone.y1 * VB_H;
  const zx2 = countingZone.x2 * VB_W;
  const zy2 = countingZone.y2 * VB_H;
  const corners: { id: Corner; cx: number; cy: number }[] = [
    { id: "tl", cx: zx1, cy: zy1 },
    { id: "tr", cx: zx2, cy: zy1 },
    { id: "bl", cx: zx1, cy: zy2 },
    { id: "br", cx: zx2, cy: zy2 },
  ];
  const roiPointsStr = roi.polygon
    .map(([x, y]) => `${(x * VB_W).toFixed(1)},${(y * VB_H).toFixed(1)}`)
    .join(" ");

  return (
    <div className="flex flex-col gap-4">
      {/* Quick 1-click presets */}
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
            onClick={() => applyPreset("reset_box")}
            className="btn-secondary text-sm px-3"
          >
            Reset Scan Box
          </button>
        </div>

      </div>

      {/* Interactive preview stage */}
      <div
        className="relative w-full aspect-video rounded-[6px] overflow-hidden select-none"
        style={{ backgroundColor: "#0A0D10", border: "1px solid var(--border-control)" }}
      >
        {previewUrl && !previewFailed ? (
          <img
            src={previewUrl}
            alt="Clean video frame preview for placing the scan box and monitoring ROI polygon"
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
          aria-label="Interactive editor for the vehicle scan box and monitoring ROI polygon"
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

          <rect
            x={zx1}
            y={zy1}
            width={Math.max(0, zx2 - zx1)}
            height={Math.max(0, zy2 - zy1)}
            fill="rgba(240, 173, 60, 0.16)"
            stroke="#F0AD3C"
            strokeWidth="4"
            style={{ cursor: "move" }}
            onPointerDown={(e) => {
              const pt = clientToNorm(e.clientX, e.clientY);
              if (!pt) return;
              e.currentTarget.setPointerCapture(e.pointerId);
              setDragTarget({ kind: "zone-move", start: pt, origin: countingZone });
            }}
          />
          <text
            x={zx1 + 10}
            y={zy1 + 24}
            fill="#F0AD3C"
            fontSize="17"
            fontWeight="700"
            pointerEvents="none"
          >
            SCAN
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

          {corners.map(({ id, cx, cy }) => (
            <g
              key={id}
              style={{ cursor: "grab" }}
              onPointerDown={(e) => {
                e.currentTarget.setPointerCapture(e.pointerId);
                setDragTarget({ kind: "zone-corner", corner: id });
              }}
            >
              <circle cx={cx} cy={cy} r={20} fill="transparent" />
              <circle cx={cx} cy={cy} r={10} fill="#F0AD3C" stroke="#11161B" strokeWidth="2.75" />
            </g>
          ))}
        </svg>
      </div>

      <p className="text-sm m-0" style={{ color: "var(--text-secondary)" }}>
        Drag the <strong style={{ color: "var(--accent-text)" }}>amber box</strong> to move it, or its <strong style={{ color: "var(--accent-text)" }}>corner circles</strong> to resize it. Each vehicle is counted once when it enters the box. Then drag the <strong style={{ color: "var(--state-smooth-text)" }}>green corners (R1..R{roi.polygon.length})</strong> to outline the monitored road zone.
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
            <legend className="text-sm font-semibold px-1">Scan Box (0.00 to 1.00)</legend>
            <div className="grid grid-cols-2 gap-3 mt-2">
              <div>
                <label htmlFor="zone-x1" className="block text-sm mb-1">
                  Left edge (X1)
                </label>
                <input
                  id="zone-x1"
                  type="number"
                  step="0.001"
                  min="0"
                  max="1"
                  className="control-input font-mono-num"
                  value={countingZone.x1}
                  onChange={(e) => handleZoneNumberChange("x1", e.target.value)}
                />
              </div>
              <div>
                <label htmlFor="zone-y1" className="block text-sm mb-1">
                  Top edge (Y1)
                </label>
                <input
                  id="zone-y1"
                  type="number"
                  step="0.001"
                  min="0"
                  max="1"
                  className="control-input font-mono-num"
                  value={countingZone.y1}
                  onChange={(e) => handleZoneNumberChange("y1", e.target.value)}
                />
              </div>
              <div>
                <label htmlFor="zone-x2" className="block text-sm mb-1">
                  Right edge (X2)
                </label>
                <input
                  id="zone-x2"
                  type="number"
                  step="0.001"
                  min="0"
                  max="1"
                  className="control-input font-mono-num"
                  value={countingZone.x2}
                  onChange={(e) => handleZoneNumberChange("x2", e.target.value)}
                />
              </div>
              <div>
                <label htmlFor="zone-y2" className="block text-sm mb-1">
                  Bottom edge (Y2)
                </label>
                <input
                  id="zone-y2"
                  type="number"
                  step="0.001"
                  min="0"
                  max="1"
                  className="control-input font-mono-num"
                  value={countingZone.y2}
                  onChange={(e) => handleZoneNumberChange("y2", e.target.value)}
                />
              </div>
            </div>
            {!zoneIsValid ? (
              <p className="text-sm m-0 mt-2" style={{ color: "var(--state-congested-text)" }} role="alert">
                The right edge must be larger than the left edge, and the bottom edge larger than the top edge, by at least 0.03.
              </p>
            ) : null}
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
                    step="0.001"
                    min="0"
                    max="1"
                    className="control-input font-mono-num"
                    value={vx}
                    onChange={(e) => handleRoiNumberChange(idx, 0, e.target.value)}
                  />
                  <input
                    aria-label={`ROI corner ${idx + 1} Y coordinate`}
                    type="number"
                    step="0.001"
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
