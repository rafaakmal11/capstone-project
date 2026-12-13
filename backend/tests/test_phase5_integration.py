from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import threading
import time

import cv2
from fastapi.testclient import TestClient
import numpy as np

from app.config import AppSettings
from app.cv.detector import DetectionEngine
from app.cv.pipeline_worker import TrafficPipeline
from app.cv.types import CATEGORY_TO_COCO_CLASS, Detection, PipelineConfig
from app.main import create_app


def _write_two_lane_video(
    path: Path,
    frame_count: int = 18,
    width: int = 640,
    height: int = 360,
    reverse: bool = False,
) -> None:
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(path), fourcc, 24.0, (width, height))
    assert writer.isOpened()
    try:
        for idx in range(frame_count):
            frame = np.zeros((height, width, 3), dtype=np.uint8)
            y_in = 40 + idx * 16 if not reverse else 300 - idx * 14
            y_in = max(0, min(height - 50, y_in))
            cv2.rectangle(frame, (180, y_in), (250, y_in + 48), (230, 230, 230), -1)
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
        return [
            Detection(
                bbox_xyxy=(float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max())),
                confidence=0.92,
                class_id=CATEGORY_TO_COCO_CLASS["car"],
                category="car",
            )
        ]

    monkeypatch.setattr(DetectionEngine, "_ensure_model_loaded", _fake_ensure)
    monkeypatch.setattr(DetectionEngine, "_run_yolo", _fake_run)


def _worker_thread_count() -> int:
    return sum(1 for t in threading.enumerate() if t.name == "traffic-cv-worker" and t.is_alive())


def test_single_worker_shared_across_concurrent_clients_and_live_config(
    monkeypatch, tmp_path: Path
) -> None:
    _install_synthetic_detector(monkeypatch)
    pipeline_creations = 0

    settings = AppSettings(
        database_url=f"sqlite:///{(tmp_path / 'p5_concurrent.db').as_posix()}",
        models_dir=tmp_path / "models",
        uploads_dir=tmp_path / "uploads",
        samples_dir=tmp_path / "samples",
        stats_flush_interval_sec=0.2,
        stream_fps=40.0,
        ws_broadcast_hz=15.0,
        auto_download_weights=False,
    )
    settings.ensure_directories()
    _write_two_lane_video(settings.samples_dir / "clip_a.mp4", frame_count=18)

    def _counting_factory(cfg: PipelineConfig) -> TrafficPipeline:
        nonlocal pipeline_creations
        pipeline_creations += 1
        return TrafficPipeline(config=cfg, models_dir=settings.models_dir, auto_download=False)

    app = create_app(settings=settings, pipeline_factory=_counting_factory)

    with TestClient(app) as client:
        r = client.post(
            "/api/sessions/start",
            json={
                "source": "clip_a.mp4",
                "source_type": "sample",
                "loop_file": True,
                "realtime_pace": False,
            },
        )
        assert r.status_code == 200

        deadline = time.monotonic() + 4.0
        while time.monotonic() < deadline:
            if client.get("/api/sessions/current").json()["frame_seq"] >= 4:
                break
            time.sleep(0.02)

        assert pipeline_creations == 1
        assert _worker_thread_count() == 1

        # Concurrent multi-client requests (MJPEG + frame + status + live config mutation).
        def _read_mjpeg() -> int:
            resp = client.get("/api/stream/video?max_frames=2&fps=60")
            assert resp.status_code == 200
            return resp.content.count(b"--frame\r\n")

        def _read_frame() -> int:
            resp = client.get("/api/stream/frame")
            assert resp.status_code == 200
            return len(resp.content)

        def _mutate_config() -> int:
            resp = client.put(
                "/api/config",
                json={
                    "detection": {
                        "model_name": "yolov8n",
                        "conf_threshold": 0.38,
                        "imgsz": 480,
                        "frame_stride": 2,
                    },
                    "analysis": {
                        "medium_threshold": 30.0,
                        "high_threshold": 60.0,
                        "hysteresis": 2.5,
                    },
                },
            )
            return resp.status_code

        with ThreadPoolExecutor(max_workers=4) as pool:
            f_m1 = pool.submit(_read_mjpeg)
            f_m2 = pool.submit(_read_mjpeg)
            f_fr = pool.submit(_read_frame)
            f_cfg = pool.submit(_mutate_config)

            assert f_m1.result() >= 2
            assert f_m2.result() >= 2
            assert f_fr.result() > 100
            assert f_cfg.result() == 200

        assert pipeline_creations == 1
        assert _worker_thread_count() == 1

        # Verify updated config took effect.
        cfg_now = client.get("/api/config").json()
        assert cfg_now["detection"]["conf_threshold"] == 0.38
        assert cfg_now["detection"]["frame_stride"] == 2
        assert cfg_now["analysis"]["medium_threshold"] == 30.0

        client.post("/api/sessions/stop")
        assert _worker_thread_count() == 0


def test_multi_source_switching_natural_completion_and_date_validation(
    monkeypatch, tmp_path: Path
) -> None:
    _install_synthetic_detector(monkeypatch)

    settings = AppSettings(
        database_url=f"sqlite:///{(tmp_path / 'p5_switch.db').as_posix()}",
        models_dir=tmp_path / "models",
        uploads_dir=tmp_path / "uploads",
        samples_dir=tmp_path / "samples",
        stats_flush_interval_sec=0.2,
        auto_download_weights=False,
    )
    settings.ensure_directories()
    _write_two_lane_video(settings.samples_dir / "clip_in.mp4", frame_count=16, reverse=False)
    _write_two_lane_video(settings.samples_dir / "clip_out.mp4", frame_count=16, reverse=True)

    app = create_app(
        settings=settings,
        pipeline_factory=lambda cfg: TrafficPipeline(
            config=cfg, models_dir=settings.models_dir, auto_download=False
        ),
    )

    with TestClient(app) as client:
        # 1. Non-looped video runs to natural completion and closes DB session automatically.
        r1 = client.post(
            "/api/sessions/start",
            json={
                "source": "clip_in.mp4",
                "source_type": "sample",
                "loop_file": False,
                "realtime_pace": False,
            },
        )
        assert r1.status_code == 200
        sid1 = r1.json()["session_id"]

        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            st = client.get("/api/sessions/current").json()
            if st["status"] == "completed":
                break
            time.sleep(0.02)

        assert client.get("/api/sessions/current").json()["status"] == "completed"
        assert _worker_thread_count() == 0
        s1_db = client.get(f"/api/analytics/sessions/{sid1}").json()
        assert s1_db["status"] == "completed"
        assert s1_db["ended_at"] is not None
        assert s1_db["incoming_count"] == 1
        assert s1_db["total_counted"] == 1

        # 2. Switch immediately to reverse-direction video -> counts outgoing cleanly.
        r2 = client.post(
            "/api/sessions/start",
            json={
                "source": "clip_out.mp4",
                "source_type": "sample",
                "loop_file": False,
                "realtime_pace": False,
            },
        )
        assert r2.status_code == 200
        sid2 = r2.json()["session_id"]

        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            st = client.get("/api/sessions/current").json()
            if st["status"] == "completed":
                break
            time.sleep(0.02)

        s2_db = client.get(f"/api/analytics/sessions/{sid2}").json()
        assert s2_db["status"] == "completed"
        assert s2_db["outgoing_count"] == 1
        assert s2_db["total_counted"] == 1

        # 3. Invalid inverted date range returns 400 cleanly across analytics endpoints.
        for path in (
            "/api/analytics/sessions",
            "/api/analytics/summary",
            "/api/analytics/snapshots",
            "/api/analytics/export/csv",
        ):
            bad = client.get(path, params={"start_date": "2026-12-20", "end_date": "2026-12-10"})
            assert bad.status_code == 400

    assert _worker_thread_count() == 0
