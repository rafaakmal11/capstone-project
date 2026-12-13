import csv
import io
from pathlib import Path
import time

import cv2
from fastapi.testclient import TestClient
import numpy as np

from app.config import AppSettings
from app.cv.detector import DetectionEngine
from app.cv.pipeline_worker import TrafficPipeline
from app.cv.types import CATEGORY_TO_COCO_CLASS, Detection, PipelineConfig
from app.main import create_app


def _write_moving_box_video(path: Path, frame_count: int = 16, width: int = 640, height: int = 360) -> None:
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(path), fourcc, 24.0, (width, height))
    assert writer.isOpened()
    try:
        for idx in range(frame_count):
            frame = np.zeros((height, width, 3), dtype=np.uint8)
            y_top = 40 + idx * 16
            cv2.rectangle(frame, (260, y_top), (340, y_top + 60), (220, 220, 220), -1)
            writer.write(frame)
    finally:
        writer.release()


def _install_synthetic_detector(monkeypatch) -> None:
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
                confidence=0.91,
                class_id=CATEGORY_TO_COCO_CLASS["car"],
                category="car",
            )
        ]

    monkeypatch.setattr(DetectionEngine, "_ensure_model_loaded", _fake_ensure)
    monkeypatch.setattr(DetectionEngine, "_run_yolo", _fake_run)


def _make_test_app(tmp_path: Path):
    settings = AppSettings(
        database_url=f"sqlite:///{(tmp_path / 'test_api.db').as_posix()}",
        models_dir=tmp_path / "models",
        uploads_dir=tmp_path / "uploads",
        samples_dir=tmp_path / "samples",
        stats_flush_interval_sec=0.2,
        stream_fps=30.0,
        ws_broadcast_hz=10.0,
        auto_download_weights=False,
    )
    settings.ensure_directories()
    _write_moving_box_video(settings.samples_dir / "sample_road.mp4", frame_count=16)

    def _pipeline_factory(cfg: PipelineConfig) -> TrafficPipeline:
        return TrafficPipeline(config=cfg, models_dir=settings.models_dir, auto_download=False)

    return create_app(settings=settings, pipeline_factory=_pipeline_factory), settings


def test_health_and_config_endpoints(monkeypatch, tmp_path: Path) -> None:
    _install_synthetic_detector(monkeypatch)
    app, _ = _make_test_app(tmp_path)

    with TestClient(app) as client:
        r_health = client.get("/api/health")
        assert r_health.status_code == 200
        body = r_health.json()
        assert body["status"] == "ok"
        assert body["worker_status"] == "idle"
        assert body["database"] == "ok"

        r_cfg = client.get("/api/config")
        assert r_cfg.status_code == 200
        assert r_cfg.json()["detection"]["model_name"] == "yolov8n"

        # Valid partial update.
        r_put = client.put(
            "/api/config",
            json={
                "detection": {
                    "model_name": "yolov8s",
                    "conf_threshold": 0.42,
                    "imgsz": 480,
                    "frame_stride": 2,
                },
                "counting_zone": {
                    "zone_id": "entry_box",
                    "x1": 0.1,
                    "y1": 0.4,
                    "x2": 0.9,
                    "y2": 0.6,
                },
            },
        )
        assert r_put.status_code == 200
        updated = r_put.json()
        assert updated["detection"]["model_name"] == "yolov8s"
        assert updated["detection"]["conf_threshold"] == 0.42
        assert updated["counting_zone"]["zone_id"] == "entry_box"
        assert updated["counting_zone"]["y2"] == 0.6

        # Invalid thresholds must return 422.
        r_bad = client.put(
            "/api/config",
            json={
                "analysis": {
                    "medium_threshold": 70.0,
                    "high_threshold": 60.0,
                }
            },
        )
        assert r_bad.status_code == 422

        # Reset restores defaults.
        r_reset = client.post("/api/config/reset")
        assert r_reset.status_code == 200
        assert r_reset.json()["detection"]["model_name"] == "yolov8n"
        assert r_reset.json()["detection"]["conf_threshold"] == 0.30


def test_video_upload_and_sources_listing(monkeypatch, tmp_path: Path) -> None:
    _install_synthetic_detector(monkeypatch)
    app, settings = _make_test_app(tmp_path)

    upload_src = tmp_path / "user_clip.mp4"
    _write_moving_box_video(upload_src, frame_count=8, width=320, height=240)

    with TestClient(app) as client:
        # Valid MP4 upload.
        with upload_src.open("rb") as f:
            r_up = client.post("/api/sources/upload", files={"file": ("user_clip.mp4", f, "video/mp4")})
        assert r_up.status_code == 201
        up_data = r_up.json()
        assert up_data["source_type"] == "upload"
        assert up_data["metadata"]["width"] == 320
        assert up_data["metadata"]["height"] == 240

        # Unsupported extension rejected.
        r_txt = client.post("/api/sources/upload", files={"file": ("notes.txt", b"hello", "text/plain")})
        assert r_txt.status_code == 400

        # Corrupt MP4 rejected and deleted.
        r_corrupt = client.post(
            "/api/sources/upload", files={"file": ("broken.mp4", b"not-a-real-mp4", "video/mp4")}
        )
        assert r_corrupt.status_code == 400
        uploaded_files = list(settings.uploads_dir.iterdir())
        assert len(uploaded_files) == 1  # Only the valid uploaded MP4 remains.

        # Generated output_*.mp4 files in samples_dir must be excluded from input source listing.
        _write_moving_box_video(settings.samples_dir / "output_annotated.mp4", frame_count=4)

        r_sources = client.get("/api/sources")
        assert r_sources.status_code == 200
        sources = r_sources.json()["sources"]
        kinds = {s["source_type"] for s in sources}
        assert {"sample", "upload", "webcam"}.issubset(kinds)
        assert not any(s["source"] == "output_annotated.mp4" for s in sources)

        # Raw unannotated preview frame works before any session starts.
        r_prev = client.get(
            "/api/sources/preview",
            params={"source": "sample_road.mp4", "source_type": "sample"},
        )
        assert r_prev.status_code == 200
        assert r_prev.headers["content-type"] == "image/jpeg"
        assert r_prev.content[:2] == b"\xff\xd8"


def test_session_streaming_websocket_reset_and_analytics(monkeypatch, tmp_path: Path) -> None:
    _install_synthetic_detector(monkeypatch)
    app, _ = _make_test_app(tmp_path)

    with TestClient(app) as client:
        # Missing video returns 404.
        r_missing = client.post(
            "/api/sessions/start",
            json={"source": "nonexistent.mp4", "source_type": "sample"},
        )
        assert r_missing.status_code == 404

        # Start looping session on synthetic sample video.
        r_start = client.post(
            "/api/sessions/start",
            json={
                "source": "sample_road.mp4",
                "source_type": "sample",
                "name": "API Integration Session",
                "loop_file": True,
                "realtime_pace": False,
            },
        )
        assert r_start.status_code == 200
        first_session_id = r_start.json()["session_id"]
        assert first_session_id is not None

        # Wait until worker produces frames and triggers at least one periodic flush.
        deadline = time.monotonic() + 5.0
        cur_data = {}
        while time.monotonic() < deadline:
            cur_data = client.get("/api/sessions/current").json()
            if cur_data["frame_seq"] >= 10 and cur_data["telemetry"] is not None:
                break
            time.sleep(0.03)

        assert cur_data["status"] == "running"
        assert cur_data["frame_seq"] >= 10
        assert cur_data["telemetry"]["active_provider"] == "SyntheticMock"

        # Single JPEG frame endpoint.
        r_frame = client.get("/api/stream/frame")
        assert r_frame.status_code == 200
        assert r_frame.headers["content-type"] == "image/jpeg"
        assert r_frame.content[:2] == b"\xff\xd8"

        # Bounded MJPEG stream endpoint.
        r_mjpeg = client.get("/api/stream/video?max_frames=2&fps=60")
        assert r_mjpeg.status_code == 200
        assert "multipart/x-mixed-replace" in r_mjpeg.headers["content-type"]
        assert r_mjpeg.content.count(b"--frame\r\n") >= 2
        assert b"Content-Type: image/jpeg" in r_mjpeg.content

        # WebSocket live telemetry endpoint.
        with client.websocket_connect("/ws/live") as ws:
            initial = ws.receive_json()
            assert initial["session_id"] == first_session_id
            assert initial["status"] == "running"
            assert initial["telemetry"] is not None
            ws.send_text("ping")
            pong = ws.receive_json()
            assert pong == {"type": "pong"}

        # Reset creates a fresh monitoring session while stream keeps running.
        r_reset = client.post("/api/sessions/reset")
        assert r_reset.status_code == 200
        second_session_id = r_reset.json()["session_id"]
        assert second_session_id is not None
        assert second_session_id != first_session_id

        time.sleep(0.25)

        # Cannot delete active running session -> 409.
        r_del_active = client.delete(f"/api/analytics/sessions/{second_session_id}")
        assert r_del_active.status_code == 409

        # Stop session cleanly.
        r_stop = client.post("/api/sessions/stop")
        assert r_stop.status_code == 200
        assert r_stop.json()["status"] == "stopped"

        # Historical analytics endpoints.
        r_sessions = client.get("/api/analytics/sessions")
        assert r_sessions.status_code == 200
        sessions = r_sessions.json()
        assert len(sessions) == 2

        r_summary = client.get("/api/analytics/summary", params={"session_id": first_session_id})
        assert r_summary.status_code == 200
        summary = r_summary.json()
        assert summary["total_sessions"] == 1
        assert summary["total_snapshots"] >= 1
        assert len(summary["timeline"]) == summary["total_snapshots"]

        r_csv = client.get("/api/analytics/export/csv", params={"session_id": first_session_id})
        assert r_csv.status_code == 200
        assert "text/csv" in r_csv.headers["content-type"]
        csv_rows = list(csv.DictReader(io.StringIO(r_csv.text)))
        assert len(csv_rows) == summary["total_snapshots"]

        # Delete stopped session succeeds.
        r_del = client.delete(f"/api/analytics/sessions/{first_session_id}")
        assert r_del.status_code == 204
        assert client.get(f"/api/analytics/sessions/{first_session_id}").status_code == 404
