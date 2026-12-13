from collections import deque
from dataclasses import replace

import cv2
import numpy as np

from .types import (
    DensityAndClassificationConfig,
    ROIConfig,
    TrackedVehicle,
    TrafficCondition,
    TrafficDensitySnapshot,
)

MASK_W = 320
MASK_H = 180


class TrafficAnalysisEngine:
    """Computes polygon ROI occupancy, smoothed composite density, and 3-tier traffic condition."""

    def __init__(
        self,
        roi_config: ROIConfig | None = None,
        analysis_config: DensityAndClassificationConfig | None = None,
    ) -> None:
        self._roi = roi_config or ROIConfig()
        self._analysis = analysis_config or DensityAndClassificationConfig()
        self._roi_mask: np.ndarray = np.zeros((MASK_H, MASK_W), dtype=np.uint8)
        self._roi_mask_pixels = 0
        self._rebuild_roi_mask()

        self._ema_score: float | None = None
        self._rolling_scores: deque[tuple[float, float]] = deque()
        self._last_timestamp: float | None = None
        self._condition: TrafficCondition = "Low / Smooth"

    @property
    def roi_config(self) -> ROIConfig:
        return self._roi

    @property
    def analysis_config(self) -> DensityAndClassificationConfig:
        return self._analysis

    def _rebuild_roi_mask(self) -> None:
        mask = np.zeros((MASK_H, MASK_W), dtype=np.uint8)
        pts = np.array(
            [
                [
                    int(round(x * (MASK_W - 1))),
                    int(round(y * (MASK_H - 1))),
                ]
                for x, y in self._roi.polygon
            ],
            dtype=np.int32,
        )
        cv2.fillPoly(mask, [pts], 1)
        self._roi_mask = mask
        self._roi_mask_pixels = int(np.count_nonzero(mask))

    def update_config(
        self,
        roi_config: ROIConfig,
        analysis_config: DensityAndClassificationConfig,
    ) -> None:
        polygon_changed = roi_config.polygon != self._roi.polygon
        self._roi = roi_config
        self._analysis = analysis_config
        if polygon_changed:
            self._rebuild_roi_mask()

    def reset(self) -> None:
        self._ema_score = None
        self._rolling_scores.clear()
        self._last_timestamp = None
        self._condition = "Low / Smooth"

    def _classify_with_hysteresis(self, score: float) -> TrafficCondition:
        med = self._analysis.medium_threshold
        high = self._analysis.high_threshold
        hyst = self._analysis.hysteresis

        if self._condition == "Low / Smooth":
            if score >= high:
                self._condition = "High / Congested"
            elif score >= med:
                self._condition = "Medium / Moderate"
        elif self._condition == "Medium / Moderate":
            if score >= high:
                self._condition = "High / Congested"
            elif score < (med - hyst):
                self._condition = "Low / Smooth"
        else:
            if score < (med - hyst):
                self._condition = "Low / Smooth"
            elif score < (high - hyst):
                self._condition = "Medium / Moderate"
        return self._condition

    def update(
        self,
        vehicles: list[TrackedVehicle],
        frame_width: int,
        frame_height: int,
        timestamp_sec: float,
    ) -> tuple[list[TrackedVehicle], TrafficDensitySnapshot]:
        roi_px = np.array(
            [[x * frame_width, y * frame_height] for x, y in self._roi.polygon],
            dtype=np.float32,
        )

        updated_vehicles: list[TrackedVehicle] = []
        roi_vehicles: list[TrackedVehicle] = []
        for vehicle in vehicles:
            inside = cv2.pointPolygonTest(roi_px, vehicle.anchor_xy, False) >= 0.0
            updated = replace(vehicle, in_roi=inside)
            updated_vehicles.append(updated)
            if inside:
                roi_vehicles.append(updated)

        vehicles_in_roi = len(roi_vehicles)

        if vehicles_in_roi > 0 and self._roi_mask_pixels > 0:
            vehicle_mask = np.zeros((MASK_H, MASK_W), dtype=np.uint8)
            scale_x = MASK_W / float(frame_width)
            scale_y = MASK_H / float(frame_height)
            for vehicle in roi_vehicles:
                x1, y1, x2, y2 = vehicle.bbox_xyxy
                mx1 = max(0, min(MASK_W - 1, int(round(x1 * scale_x))))
                my1 = max(0, min(MASK_H - 1, int(round(y1 * scale_y))))
                mx2 = max(0, min(MASK_W - 1, int(round(x2 * scale_x))))
                my2 = max(0, min(MASK_H - 1, int(round(y2 * scale_y))))
                if mx2 >= mx1 and my2 >= my1:
                    cv2.rectangle(vehicle_mask, (mx1, my1), (mx2, my2), 1, thickness=-1)
            overlap_pixels = int(np.count_nonzero(vehicle_mask & self._roi_mask))
            roi_occupancy_ratio = overlap_pixels / float(self._roi_mask_pixels)
        else:
            roi_occupancy_ratio = 0.0

        speeds = [v.speed_norm_per_sec for v in roi_vehicles if v.speed_norm_per_sec is not None]
        avg_speed = (sum(speeds) / len(speeds)) if speeds else None

        total_w = self._analysis.occupancy_weight + self._analysis.count_weight
        w_occ = self._analysis.occupancy_weight / total_w
        w_cnt = self._analysis.count_weight / total_w

        occ_norm = min(1.0, roi_occupancy_ratio / self._roi.saturation_occupancy)
        cnt_norm = min(1.0, vehicles_in_roi / float(self._roi.capacity_vehicles))
        base_score = 100.0 * (w_occ * occ_norm + w_cnt * cnt_norm)

        boost = 0.0
        if (
            self._analysis.enable_speed_congestion_boost
            and vehicles_in_roi >= self._analysis.min_vehicles_for_speed_boost
            and avg_speed is not None
            and avg_speed < self._analysis.stationary_speed_norm_per_sec
        ):
            boost = self._analysis.max_speed_congestion_boost * (
                1.0 - (avg_speed / self._analysis.stationary_speed_norm_per_sec)
            )

        raw_density_score = min(100.0, base_score + boost)

        alpha = self._analysis.ema_alpha
        if self._ema_score is None:
            self._ema_score = raw_density_score
        else:
            self._ema_score = alpha * raw_density_score + (1.0 - alpha) * self._ema_score

        if self._last_timestamp is not None and timestamp_sec < self._last_timestamp:
            self._rolling_scores.clear()
        self._last_timestamp = timestamp_sec

        self._rolling_scores.append((timestamp_sec, self._ema_score))
        cutoff = timestamp_sec - self._analysis.rolling_window_seconds
        while len(self._rolling_scores) > 1 and self._rolling_scores[0][0] < cutoff:
            self._rolling_scores.popleft()

        rolling_density_score = sum(s for _, s in self._rolling_scores) / len(self._rolling_scores)
        condition = self._classify_with_hysteresis(rolling_density_score)

        snapshot = TrafficDensitySnapshot(
            vehicles_in_roi=vehicles_in_roi,
            roi_occupancy_ratio=round(roi_occupancy_ratio, 4),
            raw_density_score=round(raw_density_score, 2),
            smoothed_density_score=round(self._ema_score, 2),
            rolling_density_score=round(rolling_density_score, 2),
            avg_roi_speed_norm_per_sec=round(avg_speed, 4) if avg_speed is not None else None,
            traffic_condition=condition,
        )
        return updated_vehicles, snapshot
