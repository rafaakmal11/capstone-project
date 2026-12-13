from pathlib import Path
import time

import cv2
import numpy as np

from app.cv.detector import DetectionEngine
from app.cv.pipeline_worker import PipelineWorker, TrafficPipeline
from app.cv.types import (
    CATEGORY_TO_COCO_CLASS,
    CountingLineConfig,
    Detection,
    DetectionConfig,
    FrameAnalysisResult,
    PipelineConfig,
    ROIConfig,
)


def _write_moving_box_video(path: Path, frame_count: int = 12, width: int = 640, height: int = 360) -> None:
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(path), fourcc, 30.0, (width, height))
    assert writer.isOpened()
    try:
        for idx in range(frame_count):
            frame = np.zeros((height, width, 3), dtype=np.uint8)
            y_top = 80 + idx * 18
            cv2.rectangle(frame, (260, y_top), (340, y_top + 60), (220, 220, 220), -1)
            writer.write(frame)
    finally:
        writer.release()


def _install_synthetic_detector(monkeypatch) -> None:
    """Stub YOLO model loading/inference so pipeline tests run without weight files."""

    def _fake_ensure(self) -> None:
        self._model = object()
        self._active_provider = "SyntheticMock"
        self._device = "cpu"
        self._loaded_key = (
            self._config.model_name,
            self._config.prefer_directml,
            self._config.prefer_mps,
            self._config.imgsz,
        )

    def _fake_run(self, frame: np.ndarray, query_conf: float) -> list[Detection]:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        ys, xs = np.where(gray > 100)
        if len(xs) == 0:
            return []
        x1, x2 = float(xs.min()), float(xs.max())
        y1, y2 = float(ys.min()), float(ys.max())
        return [
            Detection(
                bbox_xyxy=(x1, y1, x2, y2),
                confidence=0.92,
                class_id=CATEGORY_TO_COCO_CLASS["car"],
                category="car",
            )
        ]

    monkeypatch.setattr(DetectionEngine, "_ensure_model_loaded", _fake_ensure)
    monkeypatch.setattr(DetectionEngine, "_run_yolo", _fake_run)


def test_traffic_pipeline_stride_and_end_to_end(monkeypatch, tmp_path: Path) -> None:
    _install_synthetic_detector(monkeypatch)

    cfg = PipelineConfig(
        detection=DetectionConfig(frame_stride=2),
        counting_line=CountingLineConfig(p1=(0.1, 0.55), p2=(0.9, 0.55)),
        roi=ROIConfig(polygon=[(0.1, 0.2), (0.9, 0.2), (0.9, 0.9), (0.1, 0.9)]),
    )
    pipeline = TrafficPipeline(config=cfg, auto_download=False)

    clip = tmp_path / "synthetic_traffic.mp4"
    _write_moving_box_video(clip, frame_count=12)

    cap = cv2.VideoCapture(str(clip))
    results: list[FrameAnalysisResult] = []
    annotated_last = None
    idx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        idx += 1
        res, annotated = pipeline.process_frame(frame, frame_index=idx, timestamp_sec=idx / 30.0, annotate=True)
        results.append(res)
        annotated_last = annotated
    cap.release()

    assert len(results) == 12
    assert results[0].inference_ran is True
    assert results[1].inference_ran is False
    assert results[1].inference_latency_ms == 0.0
    assert results[2].inference_ran is True
    assert results[-1].counts.total_counted == 1
    assert results[-1].counts.incoming_count == 1
    assert results[-1].counts.by_category["car"] == 1
    assert annotated_last is not None and annotated_last.shape == (360, 640, 3)


def test_pipeline_worker_lifecycle_and_invalid_source(monkeypatch, tmp_path: Path) -> None:
    _install_synthetic_detector(monkeypatch)

    clip = tmp_path / "worker_clip.mp4"
    _write_moving_box_video(clip, frame_count=8)

    observed_frames: list[int] = []
    worker = PipelineWorker(on_frame_result=lambda r: observed_frames.append(r.frame_index))
    worker.start(clip, loop_file=False, realtime_pace=False)

    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        snap = worker.get_snapshot()
        if snap.status == "completed":
            break
        time.sleep(0.02)

    snap = worker.get_snapshot()
    assert snap.status == "completed"
    assert snap.frame_seq == 8
    assert snap.latest_result is not None
    assert snap.latest_jpeg is not None and len(snap.latest_jpeg) > 100
    assert observed_frames == list(range(1, 9))
    worker.stop()

    # Invalid source transitions cleanly to "error" without raising in caller thread.
    worker.start(tmp_path / "does_not_exist.mp4", loop_file=False, realtime_pace=False)
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        err_snap = worker.get_snapshot()
        if err_snap.status == "error":
            break
        time.sleep(0.02)
    err_snap = worker.get_snapshot()
    assert err_snap.status == "error"
    assert err_snap.error_message is not None
    worker.stop()
