from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
import re
import threading
from typing import BinaryIO
from urllib.parse import urlsplit
import uuid

from ..config import AppSettings
from ..cv.annotator import FrameAnnotator
from ..cv.pipeline_worker import PipelineWorker, TrafficPipeline, WorkerStatus
from ..cv.types import FrameAnalysisResult, PipelineConfig
from ..cv.video_input import (
    VideoInputManager,
    VideoSourceError,
    parse_video_source,
    redact_stream_url,
    summarize_stream_label,
    validate_and_redact_stream_url,
)
from ..db.stats_manager import StatisticsManager
from ..schemas import (
    CctvCreateRequest,
    CctvProbeResponse,
    CurrentSessionStatusSchema,
    LiveTelemetrySchema,
    PantauSemarCameraSchema,
    PantauSemarCatalogResponse,
    PantauSemarCategoryItemSchema,
    PipelineConfigSchema,
    PipelineConfigUpdateSchema,
    StartSessionRequest,
    UploadVideoResponse,
    VideoMetadataSchema,
    VideoSourceItemSchema,
)
from .pantausemar import PANTAUSEMAR_CATEGORIES, PantauSemarCatalogService

ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv", ".webm"}
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


class SourceNotFoundError(FileNotFoundError):
    """Raised when a requested video file source cannot be located."""


class InvalidSourceError(ValueError):
    """Raised when a requested video source or uploaded file is invalid."""


class ExternalCatalogError(RuntimeError):
    """Raised when an external public CCTV catalog cannot be reached."""


def _reject_pantausemar_webpage_url(raw_url: str) -> None:
    parts = urlsplit(raw_url.strip())
    host = (parts.hostname or "").lower()
    if host == "pantausemar.semarangkota.go.id":
        raise InvalidSourceError(
            "This URL is the PANTAUSEMAR web dashboard page, not a direct video stream. "
            "Select a camera from the built-in PANTAUSEMAR Kota Semarang tab or paste its "
            "https://livepantau.semarangkota.go.id/<uuid>/index.m3u8 stream URL."
        )


class TrafficSessionManager:
    """Coordinates the single CV PipelineWorker, live configuration, uploads, CCTV streams, and SQLite sessions."""

    def __init__(
        self,
        settings: AppSettings,
        stats_manager: StatisticsManager,
        pipeline_factory: Callable[[PipelineConfig], TrafficPipeline] | None = None,
        pantausemar_service: PantauSemarCatalogService | None = None,
    ) -> None:
        self._settings = settings
        self._stats = stats_manager
        self._pipeline_factory = pipeline_factory
        self._pantausemar = pantausemar_service or PantauSemarCatalogService()
        self._config: PipelineConfig = settings.default_pipeline_config()

        self._lock = threading.Lock()
        self._worker: PipelineWorker | None = None
        self._active_session_id: int | None = None
        self._active_session_name: str | None = None
        self._active_source_type: str | None = None
        self._active_source_label: str | None = None
        self._active_source_target: int | str | None = None
        self._active_source_path: str | None = None
        self._active_loop_file: bool = True

    @property
    def active_session_id(self) -> int | None:
        with self._lock:
            return self._active_session_id

    def _ensure_worker_locked(self) -> PipelineWorker:
        if self._worker is None:
            if self._pipeline_factory is not None:
                pipeline = self._pipeline_factory(self._config)
            else:
                pipeline = TrafficPipeline(
                    config=self._config,
                    models_dir=self._settings.models_dir,
                    auto_download=self._settings.auto_download_weights,
                    draw_hud=True,
                    min_render_width=960,
                )
            self._worker = PipelineWorker(
                pipeline=pipeline,
                jpeg_quality=self._settings.jpeg_quality,
                on_frame_result=self._handle_frame_result,
                on_status_change=self._handle_status_change,
            )
        return self._worker

    def _handle_frame_result(self, result: FrameAnalysisResult) -> None:
        with self._lock:
            session_id = self._active_session_id
        if session_id is not None:
            self._stats.record_frame(session_id, result)

    def _handle_status_change(self, status: WorkerStatus, error_message: str | None) -> None:
        if status not in ("completed", "error"):
            return
        with self._lock:
            session_id = self._active_session_id
            if session_id is not None:
                self._active_session_id = None
        if session_id is not None:
            self._stats.close_session(session_id, status=status, error_message=error_message)

    def _resolve_contained_file(self, base_dir: Path, raw_name: str) -> Path:
        base_resolved = base_dir.resolve()
        candidate = (base_resolved / raw_name).resolve()
        if base_resolved != candidate and base_resolved not in candidate.parents:
            raise InvalidSourceError("Invalid video filename path")
        if not candidate.exists() or not candidate.is_file():
            raise SourceNotFoundError(f"Video file not found: {raw_name}")
        return candidate

    def _resolve_source(
        self,
        raw_source: str,
        source_type: str,
    ) -> tuple[int | str, str, str, str]:
        cleaned = raw_source.strip()
        if not cleaned:
            raise InvalidSourceError("Video source must not be empty")

        if source_type == "webcam" or cleaned.lower().startswith("webcam:") or cleaned.isdigit():
            try:
                target, _, label = parse_video_source(cleaned)
            except VideoSourceError as exc:
                raise InvalidSourceError(str(exc)) from exc
            return target, "webcam", label, label

        if cleaned.lower().startswith("cctv:"):
            suffix = cleaned.split(":", 1)[1].strip()
            if not suffix.isdigit():
                raise InvalidSourceError(f"Invalid saved CCTV identifier: {cleaned}")
            row = self._stats.get_cctv_source(int(suffix))
            if row is None:
                raise SourceNotFoundError(f"Saved CCTV camera not found: {cleaned}")
            try:
                masked = validate_and_redact_stream_url(row.stream_url)
            except VideoSourceError as exc:
                raise InvalidSourceError(str(exc)) from exc
            return row.stream_url, "cctv", row.name, masked

        if source_type == "cctv" or "://" in cleaned:
            _reject_pantausemar_webpage_url(cleaned)
            try:
                masked = validate_and_redact_stream_url(cleaned)
                label = summarize_stream_label(cleaned)
            except VideoSourceError as exc:
                raise InvalidSourceError(str(exc)) from exc
            return cleaned, "cctv", label, masked

        if source_type == "sample":
            path = self._resolve_contained_file(self._settings.samples_dir, cleaned)
            return str(path), "sample", path.name, str(path)

        if source_type == "upload":
            path = self._resolve_contained_file(self._settings.uploads_dir, cleaned)
            return str(path), "upload", path.name, str(path)

        if source_type == "auto":
            for kind, directory in (
                ("sample", self._settings.samples_dir),
                ("upload", self._settings.uploads_dir),
            ):
                base_resolved = directory.resolve()
                candidate = (base_resolved / cleaned).resolve()
                if base_resolved in candidate.parents and candidate.exists() and candidate.is_file():
                    return str(candidate), kind, candidate.name, str(candidate)

        file_path = Path(cleaned).expanduser().resolve()
        if not file_path.exists() or not file_path.is_file():
            raise SourceNotFoundError(f"Video file does not exist: {cleaned}")
        return str(file_path), "file", file_path.name, str(file_path)

    def start_session(self, req: StartSessionRequest) -> CurrentSessionStatusSchema:
        target, resolved_type, label, source_path = self._resolve_source(req.source, req.source_type)
        custom_name = (req.name or "").strip()
        if resolved_type == "cctv" and custom_name and not req.source.strip().lower().startswith("cctv:"):
            label = custom_name

        effective_loop_file = False if resolved_type in ("webcam", "cctv") else req.loop_file

        # Close any currently running session before starting the new one.
        self.stop_session()

        config_dict = PipelineConfigSchema.from_dataclass(self._config).model_dump()
        session_name = custom_name or (
            f"{label} @ {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}"
        )

        db_session = self._stats.create_session(
            name=session_name,
            source_type=resolved_type,
            source_label=label,
            source_path=source_path,
            model_name=self._config.detection.model_name,
            config_dict=config_dict,
        )

        with self._lock:
            worker = self._ensure_worker_locked()
            worker.update_config(self._config)
            self._active_session_id = db_session.id
            self._active_session_name = db_session.name
            self._active_source_type = resolved_type
            self._active_source_label = label
            self._active_source_target = target
            self._active_source_path = source_path
            self._active_loop_file = effective_loop_file

        worker.start(source=target, loop_file=effective_loop_file, realtime_pace=req.realtime_pace)
        return self.get_live_status()

    def stop_session(self) -> CurrentSessionStatusSchema:
        with self._lock:
            worker = self._worker
            session_id = self._active_session_id
            self._active_session_id = None

        if worker is not None:
            worker.stop(timeout=5.0)

        if session_id is not None:
            self._stats.close_session(session_id, status="stopped")

        return self.get_live_status()

    def reset_session(self) -> CurrentSessionStatusSchema:
        with self._lock:
            worker = self._worker
            prev_session_id = self._active_session_id
            source_type = self._active_source_type
            source_label = self._active_source_label
            source_target = self._active_source_target
            source_path = self._active_source_path
            cfg = self._config

        if worker is None:
            return self.get_live_status()

        snap = worker.get_snapshot()
        is_active = snap.status in ("starting", "running")

        if prev_session_id is not None:
            self._stats.close_session(prev_session_id, status="stopped")

        if is_active and source_type is not None and source_label is not None and source_target is not None:
            safe_path = source_path or (
                redact_stream_url(str(source_target))
                if source_type == "cctv"
                else str(source_target)
            )
            new_name = f"{source_label} (Reset {datetime.now(timezone.utc).strftime('%H:%M:%S UTC')})"
            new_db = self._stats.create_session(
                name=new_name,
                source_type=source_type,
                source_label=source_label,
                source_path=safe_path,
                model_name=cfg.detection.model_name,
                config_dict=PipelineConfigSchema.from_dataclass(cfg).model_dump(),
            )
            with self._lock:
                self._active_session_id = new_db.id
                self._active_session_name = new_db.name
            worker.reset_session()
        else:
            with self._lock:
                self._active_session_id = None
            worker.reset_session()

        return self.get_live_status()

    def get_config(self) -> PipelineConfigSchema:
        with self._lock:
            return PipelineConfigSchema.from_dataclass(self._config)

    def update_config(self, patch: PipelineConfigUpdateSchema) -> PipelineConfigSchema:
        with self._lock:
            current = PipelineConfigSchema.from_dataclass(self._config)
            merged = PipelineConfigSchema(
                detection=patch.detection or current.detection,
                counting_zone=patch.counting_zone or current.counting_zone,
                roi=patch.roi or current.roi,
                analysis=patch.analysis or current.analysis,
                max_trajectory_length=(
                    patch.max_trajectory_length
                    if patch.max_trajectory_length is not None
                    else current.max_trajectory_length
                ),
            )
            new_dc = merged.to_dataclass()
            self._config = new_dc
            worker = self._worker

        if worker is not None:
            worker.update_config(new_dc)
        return merged

    def reset_config(self) -> PipelineConfigSchema:
        default_dc = self._settings.default_pipeline_config()
        with self._lock:
            self._config = default_dc
            worker = self._worker
        if worker is not None:
            worker.update_config(default_dc)
        return PipelineConfigSchema.from_dataclass(default_dc)

    def list_sources(self) -> list[VideoSourceItemSchema]:
        items: list[VideoSourceItemSchema] = []

        if self._settings.samples_dir.exists():
            for path in sorted(self._settings.samples_dir.iterdir()):
                if (
                    path.is_file()
                    and path.suffix.lower() in ALLOWED_VIDEO_EXTENSIONS
                    and not path.name.lower().startswith("output_")
                ):
                    items.append(
                        VideoSourceItemSchema(
                            id=f"sample:{path.name}",
                            label=path.name,
                            source_type="sample",
                            source=path.name,
                            size_bytes=path.stat().st_size,
                        )
                    )

        if self._settings.uploads_dir.exists():
            for path in sorted(
                self._settings.uploads_dir.iterdir(),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            ):
                if path.is_file() and path.suffix.lower() in ALLOWED_VIDEO_EXTENSIONS:
                    items.append(
                        VideoSourceItemSchema(
                            id=f"upload:{path.name}",
                            label=path.name,
                            source_type="upload",
                            source=path.name,
                            size_bytes=path.stat().st_size,
                        )
                    )

        for row in self._stats.list_cctv_sources():
            items.append(
                VideoSourceItemSchema(
                    id=f"cctv:{row.id}",
                    label=row.name,
                    source_type="cctv",
                    source=f"cctv:{row.id}",
                    size_bytes=None,
                    masked_url=redact_stream_url(row.stream_url),
                )
            )

        items.append(
            VideoSourceItemSchema(
                id="webcam:0",
                label="Local Webcam (Device 0)",
                source_type="webcam",
                source="webcam:0",
                size_bytes=None,
            )
        )
        return items

    def probe_cctv_stream(self, stream_url: str) -> CctvProbeResponse:
        cleaned = stream_url.strip()
        _reject_pantausemar_webpage_url(cleaned)
        try:
            masked = validate_and_redact_stream_url(cleaned)
            with VideoInputManager(cleaned, loop_file=False) as probe:
                meta = probe.metadata
        except VideoSourceError as exc:
            raise InvalidSourceError(str(exc)) from exc

        return CctvProbeResponse(
            reachable=True,
            masked_url=masked,
            metadata=VideoMetadataSchema.from_dataclass(meta),
        )

    def add_cctv_source(self, req: CctvCreateRequest) -> VideoSourceItemSchema:
        name = req.name.strip()
        if not name:
            raise InvalidSourceError("Camera name must not be empty")
        cleaned_url = req.stream_url.strip()
        _reject_pantausemar_webpage_url(cleaned_url)
        try:
            masked = validate_and_redact_stream_url(cleaned_url)
            if req.verify_connection:
                with VideoInputManager(cleaned_url, loop_file=False):
                    pass
        except VideoSourceError as exc:
            raise InvalidSourceError(str(exc)) from exc

        row = self._stats.create_cctv_source(name=name, stream_url=cleaned_url)
        return VideoSourceItemSchema(
            id=f"cctv:{row.id}",
            label=row.name,
            source_type="cctv",
            source=f"cctv:{row.id}",
            size_bytes=None,
            masked_url=masked,
        )

    def remove_cctv_source(self, cctv_id: int) -> None:
        if not self._stats.delete_cctv_source(cctv_id):
            raise SourceNotFoundError(f"Saved CCTV camera {cctv_id} not found")

    def list_pantausemar_cameras(
        self,
        category: str = "lalin",
        page: int = 1,
        q: str | None = None,
    ) -> PantauSemarCatalogResponse:
        try:
            res = self._pantausemar.list_cameras(
                category_key=category,
                page=page,
                search_query=q,
            )
        except Exception as exc:
            raise ExternalCatalogError(
                f"Unable to reach PANTAUSEMAR Kota Semarang catalog: {exc}"
            ) from exc

        categories = [
            PantauSemarCategoryItemSchema(key=key, label=label)
            for key, (_, label) in PANTAUSEMAR_CATEGORIES.items()
        ]
        cameras = [
            PantauSemarCameraSchema(
                id=cam.id,
                title=cam.title,
                category_key=cam.category_key,
                category_label=cam.category_label,
                status=cam.status,
                stream_url=cam.stream_url,
            )
            for cam in res.cameras
        ]
        return PantauSemarCatalogResponse(
            category_key=res.category_key,
            category_label=res.category_label,
            page=res.page,
            total_pages=res.total_pages,
            total_streams=res.total_streams,
            categories=categories,
            cameras=cameras,
        )

    def save_uploaded_video(self, filename: str, stream: BinaryIO) -> UploadVideoResponse:
        original_name = Path(filename or "").name
        ext = Path(original_name).suffix.lower()
        if ext not in ALLOWED_VIDEO_EXTENSIONS:
            raise InvalidSourceError(
                f"Unsupported video format '{ext or 'unknown'}'. Allowed: {', '.join(sorted(ALLOWED_VIDEO_EXTENSIONS))}"
            )

        safe_stem = _SAFE_FILENAME_RE.sub("_", Path(original_name).stem).strip("._") or "traffic_video"
        unique_name = f"{safe_stem[:60]}_{uuid.uuid4().hex[:8]}{ext}"
        dest_path = (self._settings.uploads_dir / unique_name).resolve()
        dest_path.parent.mkdir(parents=True, exist_ok=True)

        max_bytes = self._settings.max_upload_size_mb * 1024 * 1024
        written = 0
        try:
            with dest_path.open("wb") as out_f:
                while True:
                    chunk = stream.read(1024 * 1024)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > max_bytes:
                        raise InvalidSourceError(
                            f"Uploaded video exceeds maximum size of {self._settings.max_upload_size_mb} MB"
                        )
                    out_f.write(chunk)

            if written == 0:
                raise InvalidSourceError("Uploaded video file is empty")

            with VideoInputManager(dest_path, loop_file=False) as probe:
                meta = probe.metadata
        except Exception as exc:
            dest_path.unlink(missing_ok=True)
            if isinstance(exc, InvalidSourceError):
                raise
            raise InvalidSourceError(f"Uploaded file is not a valid decodable video: {exc}") from exc

        return UploadVideoResponse(
            filename=unique_name,
            source=unique_name,
            source_type="upload",
            size_bytes=written,
            metadata=VideoMetadataSchema.from_dataclass(meta),
        )

    def get_live_status(self) -> CurrentSessionStatusSchema:
        with self._lock:
            worker = self._worker
            session_id = self._active_session_id
            session_name = self._active_session_name
            source_type = self._active_source_type
            source_label = self._active_source_label
            loop_file = self._active_loop_file
            cfg_schema = PipelineConfigSchema.from_dataclass(self._config)

        if worker is None:
            return CurrentSessionStatusSchema(
                session_id=session_id,
                session_name=session_name,
                source_type=source_type,
                source_label=source_label,
                loop_file=loop_file,
                status="idle",
                error_message=None,
                frame_seq=0,
                video_metadata=None,
                telemetry=None,
                config=cfg_schema,
            )

        snap = worker.get_snapshot()
        return CurrentSessionStatusSchema(
            session_id=session_id,
            session_name=session_name,
            source_type=source_type,
            source_label=source_label,
            loop_file=loop_file,
            status=snap.status,
            error_message=snap.error_message,
            frame_seq=snap.frame_seq,
            video_metadata=(
                VideoMetadataSchema.from_dataclass(snap.video_metadata)
                if snap.video_metadata is not None
                else None
            ),
            telemetry=(
                LiveTelemetrySchema.from_result(snap.latest_result)
                if snap.latest_result is not None
                else None
            ),
            config=cfg_schema,
        )

    def get_source_preview_jpeg(self, raw_source: str, source_type: str = "auto") -> bytes:
        target, resolved_type, _, _ = self._resolve_source(raw_source, source_type)
        if resolved_type == "webcam":
            jpeg, _, _ = self.get_latest_frame()
            if jpeg is not None:
                return jpeg
            raise InvalidSourceError("Start webcam monitoring first to capture a live camera preview frame.")

        try:
            with VideoInputManager(target, loop_file=False) as mgr:
                ok, frame, _, _ = mgr.read()
                if not ok or frame is None:
                    raise InvalidSourceError(f"Unable to decode preview frame from {redact_stream_url(str(target)) if resolved_type == 'cctv' else raw_source}")
                return FrameAnnotator.encode_jpeg(frame, quality=self._settings.jpeg_quality)
        except VideoSourceError as exc:
            raise InvalidSourceError(str(exc)) from exc

    def get_latest_frame(self) -> tuple[bytes | None, int, WorkerStatus]:
        with self._lock:
            worker = self._worker
        if worker is None:
            return None, 0, "idle"
        snap = worker.get_snapshot()
        return snap.latest_jpeg, snap.frame_seq, snap.status

    def shutdown(self) -> None:
        self.stop_session()
