from collections import Counter, defaultdict
import json
from pathlib import Path
import sys
import tempfile
import threading
import time

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from fastapi.testclient import TestClient
import psutil
from sqlalchemy import func, select

from app.config import AppSettings
from app.cv.pipeline_worker import TrafficPipeline
from app.cv.types import (
    CountingLineConfig,
    DensityAndClassificationConfig,
    DetectionConfig,
    PipelineConfig,
    ROIConfig,
)
from app.cv.video_input import VideoInputManager
from app.db.models import CrossingEvent, MonitoringSession, TrafficSnapshot
from app.main import create_app


def _worker_threads() -> int:
    return sum(1 for t in threading.enumerate() if t.name == "traffic-cv-worker" and t.is_alive())


def _rss_mb() -> float:
    return round(psutil.Process().memory_info().rss / (1024 * 1024), 1)


def verify_tracking_and_counting_symmetry(video_path: Path) -> dict:
    """Verify tracking continuity, class-vote stabilization, and directional invert symmetry."""
    results_by_mode = {}
    for invert in (False, True):
        cfg = PipelineConfig(
            detection=DetectionConfig(model_name="yolov8n", conf_threshold=0.30, imgsz=640),
            counting_line=CountingLineConfig(p1=(0.06, 0.62), p2=(0.94, 0.62), invert_direction=invert),
            roi=ROIConfig(polygon=[(0.06, 0.34), (0.94, 0.34), (0.98, 0.94), (0.02, 0.94)]),
        )
        pipeline = TrafficPipeline(config=cfg, auto_download=False, draw_hud=False)

        track_lifespans: Counter[int] = Counter()
        raw_flips = 0
        stable_flips = 0
        last_raw: dict[int, str] = {}
        last_stable: dict[int, str] = {}
        duplicate_id_frames = 0
        last_res = None

        with VideoInputManager(video_path, loop_file=False) as mgr:
            while True:
                ok, frame, fidx, ts = mgr.read()
                if not ok or frame is None:
                    break
                res, _ = pipeline.process_frame(frame, fidx, ts, annotate=False)
                last_res = res
                ids = [v.track_id for v in res.vehicles]
                if len(ids) != len(set(ids)):
                    duplicate_id_frames += 1
                for v in res.vehicles:
                    track_lifespans[v.track_id] += 1
                    if v.track_id in last_raw and last_raw[v.track_id] != v.raw_category:
                        raw_flips += 1
                    if v.track_id in last_stable and last_stable[v.track_id] != v.category:
                        stable_flips += 1
                    last_raw[v.track_id] = v.raw_category
                    last_stable[v.track_id] = v.category

        assert last_res is not None
        lifespans = sorted(track_lifespans.values())
        key = "inverted" if invert else "normal"
        results_by_mode[key] = {
            "total_counted": last_res.counts.total_counted,
            "incoming_count": last_res.counts.incoming_count,
            "outgoing_count": last_res.counts.outgoing_count,
            "by_category": dict(last_res.counts.by_category),
            "unique_tracks": len(track_lifespans),
            "mean_track_lifespan_frames": round(sum(lifespans) / len(lifespans), 2) if lifespans else 0.0,
            "median_track_lifespan_frames": lifespans[len(lifespans) // 2] if lifespans else 0,
            "duplicate_id_frames": duplicate_id_frames,
            "raw_category_flips": raw_flips,
            "stabilized_category_flips": stable_flips,
        }

    norm = results_by_mode["normal"]
    inv = results_by_mode["inverted"]
    assert norm["duplicate_id_frames"] == 0
    assert norm["total_counted"] == norm["incoming_count"] + norm["outgoing_count"]
    assert norm["total_counted"] == sum(norm["by_category"].values())
    assert norm["incoming_count"] == inv["outgoing_count"]
    assert norm["outgoing_count"] == inv["incoming_count"]
    assert norm["stabilized_category_flips"] <= norm["raw_category_flips"]

    return {
        "symmetry_verified": True,
        "normal": norm,
        "inverted_counts": {
            "incoming": inv["incoming_count"],
            "outgoing": inv["outgoing_count"],
            "total": inv["total_counted"],
        },
    }


def verify_classification_three_tiers(video_path: Path) -> dict:
    """Verify 3-tier classification transitions and hysteresis smoothness on real highway footage."""
    cfg = PipelineConfig(
        detection=DetectionConfig(model_name="yolov8s", conf_threshold=0.30, imgsz=640),
        counting_line=CountingLineConfig(p1=(0.06, 0.62), p2=(0.94, 0.62)),
        roi=ROIConfig(
            polygon=[(0.06, 0.34), (0.94, 0.34), (0.98, 0.94), (0.02, 0.94)],
            capacity_vehicles=10,
            saturation_occupancy=0.35,
        ),
        analysis=DensityAndClassificationConfig(
            medium_threshold=20.0,
            high_threshold=40.0,
            hysteresis=3.0,
        ),
    )
    pipeline = TrafficPipeline(config=cfg, auto_download=False, draw_hud=False)

    cond_counts: Counter[str] = Counter()
    transitions = 0
    prev_cond: str | None = None
    densities: list[float] = []

    with VideoInputManager(video_path, loop_file=False) as mgr:
        while True:
            ok, frame, fidx, ts = mgr.read()
            if not ok or frame is None:
                break
            res, _ = pipeline.process_frame(frame, fidx, ts, annotate=False)
            c = res.traffic.traffic_condition
            cond_counts[c] += 1
            densities.append(res.traffic.rolling_density_score)
            if prev_cond is not None and c != prev_cond:
                transitions += 1
            prev_cond = c

    assert len(cond_counts) == 3, f"Expected all 3 tiers to activate, got {dict(cond_counts)}"
    return {
        "tiers_observed": dict(cond_counts),
        "total_state_transitions": transitions,
        "rolling_density_min": round(min(densities), 2),
        "rolling_density_max": round(max(densities), 2),
    }


def verify_multi_source_fastapi_and_cleanup() -> dict:
    """Run multiple real video sources + upload + error recovery through FastAPI and verify cleanup."""
    samples_dir = BACKEND_ROOT / "data" / "samples"
    rss_before = _rss_mb()
    threads_before = threading.active_count()

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        settings = AppSettings(
            database_url=f"sqlite:///{(tmp_path / 'p5_real.db').as_posix()}",
            models_dir=BACKEND_ROOT / "models",
            uploads_dir=tmp_path / "uploads",
            samples_dir=samples_dir,
            stats_flush_interval_sec=0.5,
            stream_fps=20.0,
            ws_broadcast_hz=5.0,
            auto_download_weights=False,
        )
        app = create_app(settings=settings)
        session_reports = []

        with TestClient(app) as client:
            # Upload a real video file copy.
            src_car = samples_dir / "car-detection.mp4"
            with src_car.open("rb") as f:
                up_resp = client.post("/api/sources/upload", files={"file": ("uploaded_urban.mp4", f, "video/mp4")})
            assert up_resp.status_code == 201, up_resp.text
            uploaded_name = up_resp.json()["source"]

            runs = [
                ("sample_video.mp4", "sample", 90),
                (uploaded_name, "upload", 90),
                ("person-bicycle-car-detection.mp4", "sample", 90),
            ]
            for source, source_type, target_frames in runs:
                r = client.post(
                    "/api/sessions/start",
                    json={
                        "source": source,
                        "source_type": source_type,
                        "loop_file": False,
                        "realtime_pace": False,
                    },
                )
                assert r.status_code == 200, r.text
                sid = r.json()["session_id"]

                deadline = time.monotonic() + 15.0
                cur = {}
                while time.monotonic() < deadline:
                    cur = client.get("/api/sessions/current").json()
                    if cur["frame_seq"] >= target_frames or cur["status"] in ("completed", "error"):
                        break
                    time.sleep(0.05)

                assert _worker_threads() <= 1
                frame_resp = client.get("/api/stream/frame")
                assert frame_resp.status_code == 200 and frame_resp.content[:2] == b"\xff\xd8"

                client.post("/api/sessions/stop")
                assert _worker_threads() == 0

                summary = client.get("/api/analytics/summary", params={"session_id": sid}).json()
                session_reports.append(
                    {
                        "session_id": sid,
                        "source": source,
                        "source_type": source_type,
                        "frames_processed": cur.get("frame_seq"),
                        "snapshots": summary["total_snapshots"],
                        "total_counted": summary["total_counted"],
                        "by_category": summary["by_category"],
                    }
                )

            # Verify invalid source error returns 404 without leaking worker threads.
            bad = client.post(
                "/api/sessions/start",
                json={"source": "does_not_exist.mp4", "source_type": "sample"},
            )
            assert bad.status_code == 404
            assert _worker_threads() == 0

            # Verify SQLite row integrity directly.
            with app.state.stats_manager._session_factory() as db:
                sess_count = db.scalar(select(func.count(MonitoringSession.id)))
                snap_count = db.scalar(select(func.count(TrafficSnapshot.id)))
                cross_count = db.scalar(select(func.count(CrossingEvent.id)))

    rss_after = _rss_mb()
    threads_after = threading.active_count()
    assert _worker_threads() == 0

    return {
        "sessions_tested": session_reports,
        "db_totals": {
            "sessions": sess_count,
            "snapshots": snap_count,
            "crossing_events": cross_count,
        },
        "resources": {
            "rss_before_mb": rss_before,
            "rss_after_mb": rss_after,
            "threads_before": threads_before,
            "threads_after": threads_after,
            "leaked_worker_threads": _worker_threads(),
        },
    }


def main() -> None:
    highway = BACKEND_ROOT / "data" / "samples" / "sample_video.mp4"
    report = {
        "tracking_and_counting_symmetry": verify_tracking_and_counting_symmetry(highway),
        "traffic_classification_three_tiers": verify_classification_three_tiers(highway),
        "multi_source_fastapi_and_cleanup": verify_multi_source_fastapi_and_cleanup(),
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
