from dataclasses import dataclass, field
from typing import Literal

VehicleCategory = Literal["car", "motorcycle", "bus", "truck"]
TrafficCondition = Literal["Low / Smooth", "Medium / Moderate", "High / Congested"]
ModelPreset = Literal["yolov8n", "yolov8s"]

MIN_ZONE_SIDE = 0.03

VEHICLE_CATEGORIES: tuple[VehicleCategory, ...] = ("car", "motorcycle", "bus", "truck")

COCO_CLASS_TO_CATEGORY: dict[int, VehicleCategory] = {
    2: "car",
    3: "motorcycle",
    5: "bus",
    7: "truck",
}

CATEGORY_TO_COCO_CLASS: dict[VehicleCategory, int] = {v: k for k, v in COCO_CLASS_TO_CATEGORY.items()}
COCO_VEHICLE_CLASS_IDS: list[int] = sorted(COCO_CLASS_TO_CATEGORY.keys())


def empty_category_counts() -> dict[VehicleCategory, int]:
    return {cat: 0 for cat in VEHICLE_CATEGORIES}


@dataclass(slots=True)
class DetectionConfig:
    model_name: ModelPreset = "yolov8n"
    conf_threshold: float = 0.30
    imgsz: int = 640
    frame_stride: int = 1
    prefer_directml: bool = True
    prefer_mps: bool = True

    def __post_init__(self) -> None:
        if not 0.05 <= self.conf_threshold <= 0.95:
            raise ValueError("conf_threshold must be between 0.05 and 0.95")
        if self.imgsz not in (320, 480, 640, 960):
            raise ValueError("imgsz must be one of 320, 480, 640, or 960")
        if self.frame_stride < 1:
            raise ValueError("frame_stride must be at least 1")


@dataclass(slots=True)
class CountingZoneConfig:
    """Rectangular scan box in normalized coordinates. A tracked vehicle is counted once when it enters."""

    zone_id: str = "scan_box"
    x1: float = 0.15
    y1: float = 0.58
    x2: float = 0.85
    y2: float = 0.74

    def __post_init__(self) -> None:
        for value in (self.x1, self.y1, self.x2, self.y2):
            if not 0.0 <= value <= 1.0:
                raise ValueError("Scan box coordinates must be normalized within [0.0, 1.0]")
        if (self.x2 - self.x1) < MIN_ZONE_SIDE or (self.y2 - self.y1) < MIN_ZONE_SIDE:
            raise ValueError(f"Scan box must be at least {MIN_ZONE_SIDE} wide and tall (x1 < x2, y1 < y2)")


@dataclass(slots=True)
class ROIConfig:
    polygon: list[tuple[float, float]] = field(
        default_factory=lambda: [
            (0.08, 0.36),
            (0.92, 0.36),
            (0.98, 0.92),
            (0.02, 0.92),
        ]
    )
    capacity_vehicles: int = 15
    saturation_occupancy: float = 0.45

    def __post_init__(self) -> None:
        if len(self.polygon) < 3:
            raise ValueError("ROI polygon requires at least 3 vertices")
        for x, y in self.polygon:
            if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
                raise ValueError("ROI polygon coordinates must be normalized within [0.0, 1.0]")
        if self.capacity_vehicles < 1:
            raise ValueError("capacity_vehicles must be at least 1")
        if not 0.05 <= self.saturation_occupancy <= 1.0:
            raise ValueError("saturation_occupancy must be between 0.05 and 1.0")


@dataclass(slots=True)
class DensityAndClassificationConfig:
    ema_alpha: float = 0.20
    rolling_window_seconds: float = 3.0
    occupancy_weight: float = 0.60
    count_weight: float = 0.40
    medium_threshold: float = 35.0
    high_threshold: float = 65.0
    hysteresis: float = 3.0
    enable_speed_congestion_boost: bool = True
    stationary_speed_norm_per_sec: float = 0.035
    min_vehicles_for_speed_boost: int = 4
    max_speed_congestion_boost: float = 12.0

    def __post_init__(self) -> None:
        if not 0.01 <= self.ema_alpha <= 1.0:
            raise ValueError("ema_alpha must be between 0.01 and 1.0")
        if self.rolling_window_seconds <= 0.0:
            raise ValueError("rolling_window_seconds must be positive")
        if self.occupancy_weight < 0.0 or self.count_weight < 0.0 or (self.occupancy_weight + self.count_weight) <= 0.0:
            raise ValueError("occupancy_weight and count_weight must be non-negative and sum to > 0")
        if not (0.0 < self.medium_threshold < self.high_threshold <= 100.0):
            raise ValueError("Thresholds must satisfy 0 < medium_threshold < high_threshold <= 100")
        if self.hysteresis < 0.0 or self.hysteresis >= (self.high_threshold - self.medium_threshold) / 2.0:
            raise ValueError("hysteresis must be non-negative and less than half the threshold gap")


@dataclass(slots=True)
class PipelineConfig:
    detection: DetectionConfig = field(default_factory=DetectionConfig)
    counting_zone: CountingZoneConfig = field(default_factory=CountingZoneConfig)
    roi: ROIConfig = field(default_factory=ROIConfig)
    analysis: DensityAndClassificationConfig = field(default_factory=DensityAndClassificationConfig)
    max_trajectory_length: int = 30


@dataclass(slots=True, frozen=True)
class Detection:
    bbox_xyxy: tuple[float, float, float, float]
    confidence: float
    class_id: int
    category: VehicleCategory


@dataclass(slots=True, frozen=True)
class TrackedVehicle:
    track_id: int
    bbox_xyxy: tuple[float, float, float, float]
    confidence: float
    category: VehicleCategory
    raw_category: VehicleCategory
    anchor_xy: tuple[float, float]
    trajectory: tuple[tuple[float, float], ...]
    in_roi: bool = False
    speed_norm_per_sec: float | None = None


@dataclass(slots=True, frozen=True)
class ZoneEntryEvent:
    zone_id: str
    track_id: int
    category: VehicleCategory
    frame_index: int
    timestamp_sec: float
    entry_xy: tuple[float, float]


@dataclass(slots=True)
class CountingSnapshot:
    total_counted: int
    by_category: dict[VehicleCategory, int]


@dataclass(slots=True, frozen=True)
class TrafficDensitySnapshot:
    vehicles_in_roi: int
    roi_occupancy_ratio: float
    raw_density_score: float
    smoothed_density_score: float
    rolling_density_score: float
    avg_roi_speed_norm_per_sec: float | None
    traffic_condition: TrafficCondition


@dataclass(slots=True)
class FrameAnalysisResult:
    frame_index: int
    timestamp_sec: float
    frame_width: int
    frame_height: int
    inference_ran: bool
    inference_latency_ms: float
    inference_fps: float
    active_provider: str
    model_name: str
    current_detected_count: int
    current_by_category: dict[VehicleCategory, int]
    vehicles: list[TrackedVehicle]
    new_entries: list[ZoneEntryEvent]
    counts: CountingSnapshot
    traffic: TrafficDensitySnapshot
