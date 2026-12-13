import cv2
import numpy as np

from .types import (
    CountingZoneConfig,
    FrameAnalysisResult,
    ROIConfig,
    TrafficCondition,
    VehicleCategory,
)

CATEGORY_COLORS_BGR: dict[VehicleCategory, tuple[int, int, int]] = {
    "car": (235, 170, 30),
    "motorcycle": (30, 190, 245),
    "bus": (90, 200, 60),
    "truck": (60, 110, 240),
}

CONDITION_COLORS_BGR: dict[TrafficCondition, tuple[int, int, int]] = {
    "Low / Smooth": (80, 200, 90),
    "Medium / Moderate": (40, 185, 245),
    "High / Congested": (65, 65, 235),
}


class FrameAnnotator:
    """Renders ROI polygon, scan box, tracked vehicles, trajectories, and HUD onto video frames."""

    def __init__(self, draw_hud: bool = True, min_render_width: int = 0) -> None:
        self._draw_hud = draw_hud
        self._min_render_width = max(0, int(min_render_width))
        self._last_entry_ts: float = -10.0

    def reset(self) -> None:
        self._last_entry_ts = -10.0

    def annotate(
        self,
        frame: np.ndarray,
        result: FrameAnalysisResult,
        roi_config: ROIConfig,
        zone_config: CountingZoneConfig,
    ) -> np.ndarray:
        orig_h, orig_w = frame.shape[:2]
        if self._min_render_width > orig_w and orig_w > 0:
            scale = self._min_render_width / float(orig_w)
            target_w = self._min_render_width
            target_h = max(2, int(round(orig_h * scale)))
            canvas = cv2.resize(frame, (target_w, target_h), interpolation=cv2.INTER_LINEAR)
        else:
            scale = 1.0
            canvas = frame.copy()
        h, w = canvas.shape[:2]

        if result.new_entries:
            self._last_entry_ts = result.timestamp_sec

        cond_color = CONDITION_COLORS_BGR[result.traffic.traffic_condition]

        # 1. Translucent ROI polygon fill (blended only within its bounding box) + outline.
        roi_pts = np.array(
            [[int(round(x * w)), int(round(y * h))] for x, y in roi_config.polygon],
            dtype=np.int32,
        )
        rx, ry, rw, rh = cv2.boundingRect(roi_pts)
        rx1, ry1 = max(0, rx), max(0, ry)
        rx2, ry2 = min(w, rx + rw), min(h, ry + rh)
        if rx2 > rx1 and ry2 > ry1:
            sub = canvas[ry1:ry2, rx1:rx2]
            overlay = sub.copy()
            shifted_pts = roi_pts - np.array([rx1, ry1], dtype=np.int32)
            cv2.fillPoly(overlay, [shifted_pts], cond_color)
            cv2.addWeighted(overlay, 0.14, sub, 0.86, 0.0, dst=sub)
        cv2.polylines(canvas, [roi_pts], isClosed=True, color=cond_color, thickness=2, lineType=cv2.LINE_AA)

        # 2. Scan box: vehicles are counted when their anchor point enters it.
        zx1, zy1 = int(round(zone_config.x1 * w)), int(round(zone_config.y1 * h))
        zx2, zy2 = int(round(zone_config.x2 * w)), int(round(zone_config.y2 * h))
        flashing = (result.timestamp_sec - self._last_entry_ts) <= 0.35
        zone_color = (80, 255, 255) if flashing else (240, 240, 240)
        zone_thickness = 4 if flashing else 2
        if zx2 > zx1 and zy2 > zy1:
            sub_zone = canvas[zy1:zy2, zx1:zx2]
            zone_fill = np.full_like(sub_zone, zone_color)
            cv2.addWeighted(zone_fill, 0.12, sub_zone, 0.88, 0.0, dst=sub_zone)
        cv2.rectangle(canvas, (zx1, zy1), (zx2, zy2), zone_color, zone_thickness, lineType=cv2.LINE_AA)
        cv2.putText(
            canvas,
            "SCAN",
            (max(4, zx1 + 6), min(h - 6, zy1 + 20)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            zone_color,
            2,
            cv2.LINE_AA,
        )

        # 3. Tracked vehicles: trajectory trails, bounding boxes, anchor dots, and clamped labels.
        for vehicle in result.vehicles:
            color = CATEGORY_COLORS_BGR[vehicle.category]
            if len(vehicle.trajectory) >= 2:
                trail_pts = np.array(
                    [[int(round(px * scale)), int(round(py * scale))] for px, py in vehicle.trajectory],
                    dtype=np.int32,
                )
                cv2.polylines(canvas, [trail_pts], isClosed=False, color=color, thickness=2, lineType=cv2.LINE_AA)

            x1, y1, x2, y2 = (int(round(v * scale)) for v in vehicle.bbox_xyxy)
            x1 = max(0, min(w - 1, x1))
            y1 = max(0, min(h - 1, y1))
            x2 = max(0, min(w - 1, x2))
            y2 = max(0, min(h - 1, y2))
            cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)

            ax, ay = int(round(vehicle.anchor_xy[0] * scale)), int(round(vehicle.anchor_xy[1] * scale))
            cv2.circle(canvas, (max(0, min(w - 1, ax)), max(0, min(h - 1, ay))), 4, color, -1, lineType=cv2.LINE_AA)

            label = f"#{vehicle.track_id} {vehicle.category.capitalize()} {vehicle.confidence:.2f}"
            (tw, th), baseline = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.48, 1)
            pad_x, pad_y = 4, 4
            box_w = tw + pad_x * 2
            box_h = th + baseline + pad_y * 2
            lx1 = max(0, min(w - box_w, x1))
            ly1 = y1 - box_h
            if ly1 < 0:
                ly1 = min(h - box_h, y1 + 2)
            lx2 = lx1 + box_w
            ly2 = ly1 + box_h
            cv2.rectangle(canvas, (lx1, ly1), (lx2, ly2), color, -1)
            cv2.putText(
                canvas,
                label,
                (lx1 + pad_x, ly2 - baseline - pad_y + 1),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.48,
                (15, 15, 15),
                1,
                cv2.LINE_AA,
            )

        # 4. Compact top-left HUD bar.
        if self._draw_hud:
            hud_lines = [
                f"{result.traffic.traffic_condition} | Density {result.traffic.rolling_density_score:.1f}",
                (
                    f"Det: {result.current_detected_count} | ROI: {result.traffic.vehicles_in_roi} "
                    f"({result.traffic.roi_occupancy_ratio * 100:.1f}%)"
                ),
                f"Counted: {result.counts.total_counted} | FPS: {result.inference_fps:.1f}",
            ]
            hud_w = min(w - 20, 440)
            hud_h = 74
            hx1, hy1 = 10, 10
            hx2, hy2 = hx1 + hud_w, min(h - 10, hy1 + hud_h)
            if hx2 > hx1 and hy2 > hy1:
                sub_hud = canvas[hy1:hy2, hx1:hx2]
                bg = np.full_like(sub_hud, (20, 24, 30))
                cv2.addWeighted(bg, 0.72, sub_hud, 0.28, 0.0, dst=sub_hud)
                cv2.rectangle(canvas, (hx1, hy1), (hx2, hy2), cond_color, 1)
                for idx, line in enumerate(hud_lines):
                    text_color = cond_color if idx == 0 else (235, 240, 245)
                    cv2.putText(
                        canvas,
                        line,
                        (hx1 + 10, hy1 + 21 + idx * 21),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.50,
                        text_color,
                        1,
                        cv2.LINE_AA,
                    )

        return canvas

    @staticmethod
    def encode_jpeg(frame: np.ndarray, quality: int = 80) -> bytes:
        ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
        if not ok:
            raise RuntimeError("Failed to encode annotated frame as JPEG")
        return buf.tobytes()
