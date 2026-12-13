from typing import Literal

from pydantic import BaseModel, Field, model_validator

from .cv.pipeline_worker import WorkerStatus
from .cv.types import (
    CountingLineConfig,
    DensityAndClassificationConfig,
    DetectionConfig,
    FrameAnalysisResult,
    ModelPreset,
    PipelineConfig,
    ROIConfig,
    TrafficCondition,
    VehicleCategory,
)
from .cv.video_input import VideoMetadata
from .db.models import MonitoringSession, TrafficSnapshot
from .db.stats_manager import format_utc_iso


class DetectionConfigSchema(BaseModel):
    model_name: ModelPreset = "yolov8n"
    conf_threshold: float = Field(default=0.30, ge=0.05, le=0.95)
    imgsz: Literal[320, 480, 640, 960] = 640
    frame_stride: int = Field(default=1, ge=1, le=10)
    prefer_directml: bool = True
    prefer_mps: bool = True


class CountingLineConfigSchema(BaseModel):
    line_id: str = Field(default="main_line", min_length=1, max_length=64)
    p1: tuple[float, float] = (0.08, 0.66)
    p2: tuple[float, float] = (0.92, 0.66)
    invert_direction: bool = False

    @model_validator(mode="after")
    def _validate_endpoints(self) -> "CountingLineConfigSchema":
        for pt in (self.p1, self.p2):
            if not (0.0 <= pt[0] <= 1.0 and 0.0 <= pt[1] <= 1.0):
                raise ValueError("Counting line coordinates must be normalized within [0.0, 1.0]")
        dx = self.p2[0] - self.p1[0]
        dy = self.p2[1] - self.p1[1]
        if (dx * dx + dy * dy) < 1e-6:
            raise ValueError("Counting line endpoints must not be identical")
        return self


class ROIConfigSchema(BaseModel):
    polygon: list[tuple[float, float]] = Field(
        default_factory=lambda: [
            (0.08, 0.36),
            (0.92, 0.36),
            (0.98, 0.92),
            (0.02, 0.92),
        ],
        min_length=3,
    )
    capacity_vehicles: int = Field(default=15, ge=1, le=200)
    saturation_occupancy: float = Field(default=0.45, ge=0.05, le=1.0)

    @model_validator(mode="after")
    def _validate_polygon(self) -> "ROIConfigSchema":
        for x, y in self.polygon:
            if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
                raise ValueError("ROI polygon coordinates must be normalized within [0.0, 1.0]")
        return self


class DensityAndClassificationConfigSchema(BaseModel):
    ema_alpha: float = Field(default=0.20, ge=0.01, le=1.0)
    rolling_window_seconds: float = Field(default=3.0, gt=0.0, le=60.0)
    occupancy_weight: float = Field(default=0.60, ge=0.0, le=1.0)
    count_weight: float = Field(default=0.40, ge=0.0, le=1.0)
    medium_threshold: float = Field(default=35.0, gt=0.0, lt=100.0)
    high_threshold: float = Field(default=65.0, gt=0.0, le=100.0)
    hysteresis: float = Field(default=3.0, ge=0.0, le=20.0)
    enable_speed_congestion_boost: bool = True
    stationary_speed_norm_per_sec: float = Field(default=0.035, gt=0.0, le=1.0)
    min_vehicles_for_speed_boost: int = Field(default=4, ge=1, le=50)
    max_speed_congestion_boost: float = Field(default=12.0, ge=0.0, le=40.0)

    @model_validator(mode="after")
    def _validate_thresholds(self) -> "DensityAndClassificationConfigSchema":
        if (self.occupancy_weight + self.count_weight) <= 0.0:
            raise ValueError("occupancy_weight and count_weight must sum to > 0")
        if not (self.medium_threshold < self.high_threshold):
            raise ValueError("medium_threshold must be strictly less than high_threshold")
        if self.hysteresis >= (self.high_threshold - self.medium_threshold) / 2.0:
            raise ValueError("hysteresis must be less than half the threshold gap")
        return self


class PipelineConfigSchema(BaseModel):
    detection: DetectionConfigSchema = Field(default_factory=DetectionConfigSchema)
    counting_line: CountingLineConfigSchema = Field(default_factory=CountingLineConfigSchema)
    roi: ROIConfigSchema = Field(default_factory=ROIConfigSchema)
    analysis: DensityAndClassificationConfigSchema = Field(
        default_factory=DensityAndClassificationConfigSchema
    )
    max_trajectory_length: int = Field(default=30, ge=2, le=120)

    def to_dataclass(self) -> PipelineConfig:
        return PipelineConfig(
            detection=DetectionConfig(
                model_name=self.detection.model_name,
                conf_threshold=self.detection.conf_threshold,
                imgsz=self.detection.imgsz,
                frame_stride=self.detection.frame_stride,
                prefer_directml=self.detection.prefer_directml,
                prefer_mps=self.detection.prefer_mps,
            ),
            counting_line=CountingLineConfig(
                line_id=self.counting_line.line_id,
                p1=self.counting_line.p1,
                p2=self.counting_line.p2,
                invert_direction=self.counting_line.invert_direction,
            ),
            roi=ROIConfig(
                polygon=list(self.roi.polygon),
                capacity_vehicles=self.roi.capacity_vehicles,
                saturation_occupancy=self.roi.saturation_occupancy,
            ),
            analysis=DensityAndClassificationConfig(
                ema_alpha=self.analysis.ema_alpha,
                rolling_window_seconds=self.analysis.rolling_window_seconds,
                occupancy_weight=self.analysis.occupancy_weight,
                count_weight=self.analysis.count_weight,
                medium_threshold=self.analysis.medium_threshold,
                high_threshold=self.analysis.high_threshold,
                hysteresis=self.analysis.hysteresis,
                enable_speed_congestion_boost=self.analysis.enable_speed_congestion_boost,
                stationary_speed_norm_per_sec=self.analysis.stationary_speed_norm_per_sec,
                min_vehicles_for_speed_boost=self.analysis.min_vehicles_for_speed_boost,
                max_speed_congestion_boost=self.analysis.max_speed_congestion_boost,
            ),
            max_trajectory_length=self.max_trajectory_length,
        )

    @classmethod
    def from_dataclass(cls, cfg: PipelineConfig) -> "PipelineConfigSchema":
        return cls(
            detection=DetectionConfigSchema(
                model_name=cfg.detection.model_name,
                conf_threshold=cfg.detection.conf_threshold,
                imgsz=cfg.detection.imgsz,  # type: ignore[arg-type]
                frame_stride=cfg.detection.frame_stride,
                prefer_directml=cfg.detection.prefer_directml,
                prefer_mps=cfg.detection.prefer_mps,
            ),
            counting_line=CountingLineConfigSchema(
                line_id=cfg.counting_line.line_id,
                p1=cfg.counting_line.p1,
                p2=cfg.counting_line.p2,
                invert_direction=cfg.counting_line.invert_direction,
            ),
            roi=ROIConfigSchema(
                polygon=list(cfg.roi.polygon),
                capacity_vehicles=cfg.roi.capacity_vehicles,
                saturation_occupancy=cfg.roi.saturation_occupancy,
            ),
            analysis=DensityAndClassificationConfigSchema(
                ema_alpha=cfg.analysis.ema_alpha,
                rolling_window_seconds=cfg.analysis.rolling_window_seconds,
                occupancy_weight=cfg.analysis.occupancy_weight,
                count_weight=cfg.analysis.count_weight,
                medium_threshold=cfg.analysis.medium_threshold,
                high_threshold=cfg.analysis.high_threshold,
                hysteresis=cfg.analysis.hysteresis,
                enable_speed_congestion_boost=cfg.analysis.enable_speed_congestion_boost,
                stationary_speed_norm_per_sec=cfg.analysis.stationary_speed_norm_per_sec,
                min_vehicles_for_speed_boost=cfg.analysis.min_vehicles_for_speed_boost,
                max_speed_congestion_boost=cfg.analysis.max_speed_congestion_boost,
            ),
            max_trajectory_length=cfg.max_trajectory_length,
        )


class PipelineConfigUpdateSchema(BaseModel):
    detection: DetectionConfigSchema | None = None
    counting_line: CountingLineConfigSchema | None = None
    roi: ROIConfigSchema | None = None
    analysis: DensityAndClassificationConfigSchema | None = None
    max_trajectory_length: int | None = Field(default=None, ge=2, le=120)


class VideoMetadataSchema(BaseModel):
    source_label: str
    is_live_camera: bool
    is_network_stream: bool = False
    width: int
    height: int
    fps: float
    total_frames: int | None

    @classmethod
    def from_dataclass(cls, meta: VideoMetadata) -> "VideoMetadataSchema":
        return cls(
            source_label=meta.source_label,
            is_live_camera=meta.is_live_camera,
            is_network_stream=meta.is_network_stream,
            width=meta.width,
            height=meta.height,
            fps=meta.fps,
            total_frames=meta.total_frames,
        )


class CountingSnapshotSchema(BaseModel):
    total_counted: int
    incoming_count: int
    outgoing_count: int
    by_category: dict[VehicleCategory, int]
    incoming_by_category: dict[VehicleCategory, int]
    outgoing_by_category: dict[VehicleCategory, int]


class TrafficDensitySnapshotSchema(BaseModel):
    vehicles_in_roi: int
    roi_occupancy_ratio: float
    raw_density_score: float
    smoothed_density_score: float
    rolling_density_score: float
    avg_roi_speed_norm_per_sec: float | None
    traffic_condition: TrafficCondition


class LiveTelemetrySchema(BaseModel):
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
    counts: CountingSnapshotSchema
    traffic: TrafficDensitySnapshotSchema

    @classmethod
    def from_result(cls, res: FrameAnalysisResult) -> "LiveTelemetrySchema":
        return cls(
            frame_index=res.frame_index,
            timestamp_sec=res.timestamp_sec,
            frame_width=res.frame_width,
            frame_height=res.frame_height,
            inference_ran=res.inference_ran,
            inference_latency_ms=res.inference_latency_ms,
            inference_fps=res.inference_fps,
            active_provider=res.active_provider,
            model_name=res.model_name,
            current_detected_count=res.current_detected_count,
            current_by_category=dict(res.current_by_category),
            counts=CountingSnapshotSchema(
                total_counted=res.counts.total_counted,
                incoming_count=res.counts.incoming_count,
                outgoing_count=res.counts.outgoing_count,
                by_category=dict(res.counts.by_category),
                incoming_by_category=dict(res.counts.incoming_by_category),
                outgoing_by_category=dict(res.counts.outgoing_by_category),
            ),
            traffic=TrafficDensitySnapshotSchema(
                vehicles_in_roi=res.traffic.vehicles_in_roi,
                roi_occupancy_ratio=res.traffic.roi_occupancy_ratio,
                raw_density_score=res.traffic.raw_density_score,
                smoothed_density_score=res.traffic.smoothed_density_score,
                rolling_density_score=res.traffic.rolling_density_score,
                avg_roi_speed_norm_per_sec=res.traffic.avg_roi_speed_norm_per_sec,
                traffic_condition=res.traffic.traffic_condition,
            ),
        )


class CurrentSessionStatusSchema(BaseModel):
    session_id: int | None
    session_name: str | None
    source_type: str | None
    source_label: str | None
    loop_file: bool
    status: WorkerStatus
    error_message: str | None
    frame_seq: int
    video_metadata: VideoMetadataSchema | None
    telemetry: LiveTelemetrySchema | None
    config: PipelineConfigSchema


class StartSessionRequest(BaseModel):
    source: str = Field(..., min_length=1, max_length=1024)
    source_type: Literal["auto", "sample", "upload", "file", "webcam", "cctv"] = "auto"
    name: str | None = Field(default=None, max_length=160)
    loop_file: bool = True
    realtime_pace: bool = True


class VideoSourceItemSchema(BaseModel):
    id: str
    label: str
    source_type: Literal["sample", "upload", "webcam", "cctv"]
    source: str
    size_bytes: int | None = None
    masked_url: str | None = None


class CctvProbeRequest(BaseModel):
    stream_url: str = Field(..., min_length=1, max_length=1024)


class CctvProbeResponse(BaseModel):
    reachable: bool = True
    masked_url: str
    metadata: VideoMetadataSchema


class CctvCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    stream_url: str = Field(..., min_length=1, max_length=1024)
    verify_connection: bool = True


class PantauSemarCategoryItemSchema(BaseModel):
    key: str
    label: str


class PantauSemarCameraSchema(BaseModel):
    id: str
    title: str
    category_key: str
    category_label: str
    status: str
    stream_url: str


class PantauSemarCatalogResponse(BaseModel):
    category_key: str
    category_label: str
    page: int
    total_pages: int
    total_streams: int
    categories: list[PantauSemarCategoryItemSchema]
    cameras: list[PantauSemarCameraSchema]


class SourcesListResponse(BaseModel):
    sources: list[VideoSourceItemSchema]


class UploadVideoResponse(BaseModel):
    filename: str
    source: str
    source_type: Literal["upload"] = "upload"
    size_bytes: int
    metadata: VideoMetadataSchema


class SessionSummarySchema(BaseModel):
    id: int
    name: str
    source_type: str
    source_label: str
    model_name: str
    status: str
    error_message: str | None
    started_at: str
    ended_at: str | None
    total_counted: int
    incoming_count: int
    outgoing_count: int
    car_count: int
    motorcycle_count: int
    bus_count: int
    truck_count: int
    avg_density_score: float
    peak_density_score: float
    dominant_condition: str

    @classmethod
    def from_orm_row(cls, row: MonitoringSession) -> "SessionSummarySchema":
        return cls(
            id=row.id,
            name=row.name,
            source_type=row.source_type,
            source_label=row.source_label,
            model_name=row.model_name,
            status=row.status,
            error_message=row.error_message,
            started_at=format_utc_iso(row.started_at) or "",
            ended_at=format_utc_iso(row.ended_at),
            total_counted=row.total_counted,
            incoming_count=row.incoming_count,
            outgoing_count=row.outgoing_count,
            car_count=row.car_count,
            motorcycle_count=row.motorcycle_count,
            bus_count=row.bus_count,
            truck_count=row.truck_count,
            avg_density_score=row.avg_density_score,
            peak_density_score=row.peak_density_score,
            dominant_condition=row.dominant_condition,
        )


class SnapshotRecordSchema(BaseModel):
    id: int
    session_id: int
    recorded_at: str
    video_timestamp_sec: float
    frame_index: int
    current_detected_count: int
    vehicles_in_roi: int
    roi_occupancy_ratio: float
    raw_density_score: float
    smoothed_density_score: float
    rolling_density_score: float
    traffic_condition: str
    inference_fps: float
    total_counted: int
    incoming_count: int
    outgoing_count: int
    interval_total_counted: int
    interval_incoming_count: int
    interval_outgoing_count: int
    car_count: int
    motorcycle_count: int
    bus_count: int
    truck_count: int

    @classmethod
    def from_orm_row(cls, row: TrafficSnapshot) -> "SnapshotRecordSchema":
        return cls(
            id=row.id,
            session_id=row.session_id,
            recorded_at=format_utc_iso(row.recorded_at) or "",
            video_timestamp_sec=row.video_timestamp_sec,
            frame_index=row.frame_index,
            current_detected_count=row.current_detected_count,
            vehicles_in_roi=row.vehicles_in_roi,
            roi_occupancy_ratio=row.roi_occupancy_ratio,
            raw_density_score=row.raw_density_score,
            smoothed_density_score=row.smoothed_density_score,
            rolling_density_score=row.rolling_density_score,
            traffic_condition=row.traffic_condition,
            inference_fps=row.inference_fps,
            total_counted=row.total_counted,
            incoming_count=row.incoming_count,
            outgoing_count=row.outgoing_count,
            interval_total_counted=row.interval_total_counted,
            interval_incoming_count=row.interval_incoming_count,
            interval_outgoing_count=row.interval_outgoing_count,
            car_count=row.car_count,
            motorcycle_count=row.motorcycle_count,
            bus_count=row.bus_count,
            truck_count=row.truck_count,
        )


class ConditionDistributionItemSchema(BaseModel):
    condition: str
    count: int
    percentage: float


class AnalyticsSummarySchema(BaseModel):
    total_sessions: int
    total_snapshots: int
    total_counted: int
    incoming_count: int
    outgoing_count: int
    by_category: dict[VehicleCategory, int]
    avg_density_score: float
    peak_density_score: float
    avg_occupancy_ratio: float
    condition_distribution: list[ConditionDistributionItemSchema]
    timeline: list[SnapshotRecordSchema]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    app_name: str
    worker_status: WorkerStatus
    active_session_id: int | None
    database: Literal["ok"]
