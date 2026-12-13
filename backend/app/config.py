from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from .cv.types import DetectionConfig, ModelPreset, PipelineConfig

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="TRAFFIC_",
        env_file=(str(REPO_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Real-Time Traffic Monitoring System"
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ]
    )
    database_url: str = Field(
        default_factory=lambda: f"sqlite:///{(BACKEND_DIR / 'data' / 'traffic_monitor.db').as_posix()}"
    )
    models_dir: Path = Field(default_factory=lambda: BACKEND_DIR / "models")
    uploads_dir: Path = Field(default_factory=lambda: BACKEND_DIR / "uploads")
    samples_dir: Path = Field(default_factory=lambda: BACKEND_DIR / "data" / "samples")

    stats_flush_interval_sec: float = Field(default=5.0, ge=0.2, le=300.0)
    stream_fps: float = Field(default=15.0, ge=1.0, le=60.0)
    ws_broadcast_hz: float = Field(default=3.0, ge=0.5, le=20.0)
    jpeg_quality: int = Field(default=80, ge=30, le=95)

    default_model_preset: ModelPreset = "yolov8n"
    default_conf_threshold: float = Field(default=0.30, ge=0.05, le=0.95)
    default_imgsz: int = Field(default=640)
    default_frame_stride: int = Field(default=1, ge=1, le=10)
    auto_download_weights: bool = True
    max_upload_size_mb: int = Field(default=250, ge=5, le=2048)

    def ensure_directories(self) -> None:
        if self.database_url.startswith("sqlite:///"):
            db_path_str = self.database_url.removeprefix("sqlite:///")
            if db_path_str and db_path_str != ":memory:":
                Path(db_path_str).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        self.samples_dir.mkdir(parents=True, exist_ok=True)

    def default_pipeline_config(self) -> PipelineConfig:
        return PipelineConfig(
            detection=DetectionConfig(
                model_name=self.default_model_preset,
                conf_threshold=self.default_conf_threshold,
                imgsz=self.default_imgsz,
                frame_stride=self.default_frame_stride,
            )
        )
