from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
import threading
import time
from typing import Literal

import numpy as np

from .analyzer import TrafficAnalysisEngine
from .annotator import FrameAnnotator
from .counter import CountingEngine
from .detector import DetectionEngine
from .tracker import TrackingEngine
from .types import (
    FrameAnalysisResult,
    PipelineConfig,
    TrackedVehicle,
    VehicleCategory,
    empty_category_counts,
)
from .video_input import VideoInputManager, VideoMetadata

WorkerStatus = Literal["idle", "starting", "running", "stopped", "completed", "error"]


@dataclass(slots=True, frozen=True)
class WorkerSnapshot:
    status: WorkerStatus
    error_message: str | None
    video_metadata: VideoMetadata | None
    latest_result: FrameAnalysisResult | None
    latest_jpeg: bytes | None
    frame_seq: int


class TrafficPipeline:
    """Orchestrates detection, ByteTrack tracking, virtual-line counting, ROI density, and annotation."""

    def __init__(
        self,
        config: PipelineConfig | None = None,
        models_dir: Path | None = None,
        auto_download: bool = True,
        draw_hud: bool = True,
        min_render_width: int = 0,
    ) -> None:
        self._config = config or PipelineConfig()
        self._detector = DetectionEngine(
            config=self._config.detection,
            models_dir=models_dir,
            auto_download=auto_download,
        )
        self._tracker = TrackingEngine(
            conf_threshold=self._config.detection.conf_threshold,
            max_trajectory_length=self._config.max_trajectory_length,
        )
        self._counter = CountingEngine(config=self._config.counting_line)
        self._analyzer = TrafficAnalysisEngine(
            roi_config=self._config.roi,
            analysis_config=self._config.analysis,
        )
        self._annotator = FrameAnnotator(draw_hud=draw_hud, min_render_width=min_render_width)

        self._last_vehicles: list[TrackedVehicle] = []
        self._has_processed_frame = False
        self._inference_latencies_ms: deque[float] = deque(maxlen=20)

    @property
    def config(self) -> PipelineConfig:
        return self._config

    @property
    def active_provider(self) -> str:
        return self._detector.active_provider

    def update_config(self, new_config: PipelineConfig) -> None:
        self._config = new_config
        self._detector.update_config(new_config.detection)
        self._tracker.update_config(
            conf_threshold=new_config.detection.conf_threshold,
            max_trajectory_length=new_config.max_trajectory_length,
        )
        self._counter.update_config(new_config.counting_line)
        self._analyzer.update_config(new_config.roi, new_config.analysis)

    def reset_session(self) -> None:
        self._tracker.reset()
        self._counter.reset()
        self._analyzer.reset()
        self._annotator.reset()
        self._last_vehicles = []
        self._has_processed_frame = False
        self._inference_latencies_ms.clear()

    def process_frame(
        self,
        frame: np.ndarray,
        frame_index: int,
        timestamp_sec: float,
        annotate: bool = True,
    ) -> tuple[FrameAnalysisResult, np.ndarray | None]:
        frame_height, frame_width = frame.shape[:2]
        stride = self._config.detection.frame_stride
        run_inference = (not self._has_processed_frame) or ((frame_index - 1) % stride == 0)

        if run_inference:
            t0 = time.perf_counter()
            detections = self._detector.detect_for_tracker(frame)
            tracked = self._tracker.update(
                detections=detections,
                frame_shape=(frame_height, frame_width),
                timestamp_sec=timestamp_sec,
            )
            latency_ms = (time.perf_counter() - t0) * 1000.0
            self._inference_latencies_ms.append(latency_ms)
            self._last_vehicles = tracked
            self._has_processed_frame = True
        else:
            latency_ms = 0.0

        mean_latency = (
            sum(self._inference_latencies_ms) / len(self._inference_latencies_ms)
            if self._inference_latencies_ms
            else 0.0
        )
        inference_fps = round(1000.0 / mean_latency, 2) if mean_latency > 0.0 else 0.0

        vehicles_with_roi, traffic_snapshot = self._analyzer.update(
            vehicles=self._last_vehicles,
            frame_width=frame_width,
            frame_height=frame_height,
            timestamp_sec=timestamp_sec,
        )
        self._last_vehicles = vehicles_with_roi

        new_crossings, counting_snapshot = self._counter.update(
            vehicles=vehicles_with_roi,
            frame_width=frame_width,
            frame_height=frame_height,
            frame_index=frame_index,
            timestamp_sec=timestamp_sec,
        )

        current_by_category: dict[VehicleCategory, int] = empty_category_counts()
        for vehicle in vehicles_with_roi:
            current_by_category[vehicle.category] += 1

        result = FrameAnalysisResult(
            frame_index=frame_index,
            timestamp_sec=round(timestamp_sec, 4),
            frame_width=frame_width,
            frame_height=frame_height,
            inference_ran=run_inference,
            inference_latency_ms=round(latency_ms, 2),
            inference_fps=inference_fps,
            active_provider=self._detector.active_provider,
            model_name=self._config.detection.model_name,
            current_detected_count=len(vehicles_with_roi),
            current_by_category=current_by_category,
            vehicles=vehicles_with_roi,
            new_crossings=new_crossings,
            counts=counting_snapshot,
            traffic=traffic_snapshot,
        )

        annotated_frame = (
            self._annotator.annotate(
                frame=frame,
                result=result,
                roi_config=self._config.roi,
                line_config=self._config.counting_line,
            )
            if annotate
            else None
        )
        return result, annotated_frame


class PipelineWorker:
    """Dedicated background worker thread running video capture and CV inference independently of clients."""

    def __init__(
        self,
        pipeline: TrafficPipeline | None = None,
        jpeg_quality: int = 80,
        on_frame_result: Callable[[FrameAnalysisResult], None] | None = None,
        on_status_change: Callable[[WorkerStatus, str | None], None] | None = None,
    ) -> None:
        self._pipeline = pipeline or TrafficPipeline()
        self._jpeg_quality = jpeg_quality
        self._on_frame_result = on_frame_result
        self._on_status_change = on_status_change

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._status: WorkerStatus = "idle"
        self._error_message: str | None = None
        self._video_metadata: VideoMetadata | None = None
        self._latest_result: FrameAnalysisResult | None = None
        self._latest_jpeg: bytes | None = None
        self._frame_seq: int = 0

        self._pending_config: PipelineConfig | None = None
        self._pending_reset: bool = False

    @property
    def pipeline(self) -> TrafficPipeline:
        return self._pipeline

    def start(
        self,
        source: int | str | Path,
        loop_file: bool = False,
        realtime_pace: bool = True,
    ) -> None:
        self.stop(timeout=5.0)
        with self._lock:
            self._stop_event.clear()
            self._status = "starting"
            self._error_message = None
            self._video_metadata = None
            self._latest_result = None
            self._latest_jpeg = None
            self._frame_seq = 0
            self._pending_reset = False
            self._pipeline.reset_session()
            self._thread = threading.Thread(
                target=self._run_loop,
                args=(source, loop_file, realtime_pace),
                name="traffic-cv-worker",
                daemon=True,
            )
            self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        with self._lock:
            thread = self._thread
            self._stop_event.set()

        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)

        with self._lock:
            if not (thread is not None and thread.is_alive()):
                self._thread = None
            if self._status in ("starting", "running"):
                self._status = "stopped"

    def reset_session(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                self._pending_reset = True
            else:
                self._pipeline.reset_session()
                self._latest_result = None
                self._latest_jpeg = None

    def update_config(self, new_config: PipelineConfig) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                self._pending_config = new_config
            else:
                self._pipeline.update_config(new_config)

    def get_snapshot(self) -> WorkerSnapshot:
        with self._lock:
            return WorkerSnapshot(
                status=self._status,
                error_message=self._error_message,
                video_metadata=self._video_metadata,
                latest_result=self._latest_result,
                latest_jpeg=self._latest_jpeg,
                frame_seq=self._frame_seq,
            )

    def _notify_status(self, status: WorkerStatus, error_message: str | None = None) -> None:
        if self._on_status_change is not None:
            self._on_status_change(status, error_message)

    def _run_loop(
        self,
        source: int | str | Path,
        loop_file: bool,
        realtime_pace: bool,
    ) -> None:
        video_mgr = VideoInputManager(source=source, loop_file=loop_file)
        final_status: WorkerStatus | None = None
        final_error: str | None = None
        try:
            meta = video_mgr.open()
            with self._lock:
                self._video_metadata = meta
                self._status = "running"
            self._notify_status("running", None)

            frame_budget = (1.0 / meta.fps) if meta.fps > 0.0 else 0.0

            while not self._stop_event.is_set():
                loop_t0 = time.perf_counter()

                with self._lock:
                    pending_cfg = self._pending_config
                    self._pending_config = None
                    pending_rst = self._pending_reset
                    self._pending_reset = False

                if pending_cfg is not None:
                    self._pipeline.update_config(pending_cfg)
                if pending_rst:
                    self._pipeline.reset_session()

                ok, frame, frame_index, timestamp_sec = video_mgr.read()
                if not ok or frame is None:
                    if meta.is_network_stream and not self._stop_event.is_set():
                        recovered = False
                        for retry_delay in (0.5, 1.0, 2.0):
                            if self._stop_event.wait(timeout=retry_delay):
                                break
                            if video_mgr.reconnect():
                                ok, frame, frame_index, timestamp_sec = video_mgr.read()
                                if ok and frame is not None:
                                    recovered = True
                                    break
                        if recovered and frame is not None:
                            pass
                        else:
                            with self._lock:
                                if not self._stop_event.is_set():
                                    final_error = (
                                        "Lost connection to CCTV stream and automatic reconnection failed."
                                    )
                                    self._status = "error"
                                    self._error_message = final_error
                                    final_status = "error"
                            break
                    else:
                        with self._lock:
                            if not self._stop_event.is_set():
                                self._status = "completed"
                                final_status = "completed"
                        break

                result, annotated = self._pipeline.process_frame(
                    frame=frame,
                    frame_index=frame_index,
                    timestamp_sec=timestamp_sec,
                    annotate=True,
                )
                jpeg_bytes = FrameAnnotator.encode_jpeg(annotated, quality=self._jpeg_quality)

                with self._lock:
                    self._latest_result = result
                    self._latest_jpeg = jpeg_bytes
                    self._frame_seq += 1

                if self._on_frame_result is not None:
                    self._on_frame_result(result)

                if realtime_pace and not meta.is_live_camera and frame_budget > 0.0:
                    elapsed = time.perf_counter() - loop_t0
                    remaining = frame_budget - elapsed
                    if remaining > 0.001:
                        self._stop_event.wait(timeout=remaining)
        except Exception as exc:
            final_status = "error"
            final_error = str(exc)
            with self._lock:
                self._status = "error"
                self._error_message = final_error
        finally:
            video_mgr.close()
            with self._lock:
                if self._stop_event.is_set() and self._status in ("starting", "running"):
                    self._status = "stopped"
                    final_status = "stopped"
            if final_status is not None:
                self._notify_status(final_status, final_error)
