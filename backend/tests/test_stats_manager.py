import csv
import io
from pathlib import Path
import time

from app.cv.types import (
    CountingSnapshot,
    FrameAnalysisResult,
    LineCrossingEvent,
    TrafficCondition,
    TrafficDensitySnapshot,
    empty_category_counts,
)
from app.db.database import create_db_engine, create_session_factory, init_db
from app.db.stats_manager import StatisticsManager


def _make_result(
    frame_index: int,
    timestamp_sec: float,
    total_counted: int,
    incoming: int,
    outgoing: int,
    cars: int,
    trucks: int,
    rolling_density: float,
    condition: TrafficCondition,
    crossings: list[LineCrossingEvent] | None = None,
) -> FrameAnalysisResult:
    by_cat = empty_category_counts()
    by_cat["car"] = cars
    by_cat["truck"] = trucks
    inc_cat = empty_category_counts()
    inc_cat["car"] = incoming
    out_cat = empty_category_counts()
    out_cat["truck"] = outgoing
    curr_cat = empty_category_counts()
    curr_cat["car"] = 2

    return FrameAnalysisResult(
        frame_index=frame_index,
        timestamp_sec=timestamp_sec,
        frame_width=1280,
        frame_height=720,
        inference_ran=True,
        inference_latency_ms=14.0,
        inference_fps=71.4,
        active_provider="TestProvider",
        model_name="yolov8n",
        current_detected_count=2,
        current_by_category=curr_cat,
        vehicles=[],
        new_crossings=crossings or [],
        counts=CountingSnapshot(
            total_counted=total_counted,
            incoming_count=incoming,
            outgoing_count=outgoing,
            by_category=by_cat,
            incoming_by_category=inc_cat,
            outgoing_by_category=out_cat,
        ),
        traffic=TrafficDensitySnapshot(
            vehicles_in_roi=2,
            roi_occupancy_ratio=0.18,
            raw_density_score=rolling_density,
            smoothed_density_score=rolling_density,
            rolling_density_score=rolling_density,
            avg_roi_speed_norm_per_sec=0.12,
            traffic_condition=condition,
        ),
    )


def test_periodic_flush_deduplication_and_crossings(tmp_path: Path) -> None:
    engine = create_db_engine(f"sqlite:///{(tmp_path / 'stats.db').as_posix()}")
    init_db(engine)
    stats = StatisticsManager(create_session_factory(engine), flush_interval_sec=0.15)

    try:
        sess = stats.create_session(
            name="Highway Test",
            source_type="sample",
            source_label="sample_video.mp4",
            source_path="/tmp/sample_video.mp4",
            model_name="yolov8n",
            config_dict={"model": "yolov8n"},
        )

        evt1 = LineCrossingEvent("main_line", 1, "car", "incoming", 2, 0.06, (500.0, 400.0))
        flushed_1 = stats.record_frame(sess.id, _make_result(1, 0.03, 0, 0, 0, 0, 0, 12.0, "Low / Smooth"))
        flushed_2 = stats.record_frame(
            sess.id, _make_result(2, 0.06, 1, 1, 0, 1, 0, 18.0, "Low / Smooth", [evt1])
        )
        assert flushed_1 is False
        assert flushed_2 is False
        assert len(stats.query_snapshots(session_id=sess.id)) == 0

        # Explicit flush persists 1 snapshot and crossing event.
        assert stats.flush(sess.id) is True
        assert stats.flush(sess.id) is False  # No duplicate flush when window empty.

        # Re-recording same frame_index must not produce a duplicate snapshot.
        stats.record_frame(sess.id, _make_result(2, 0.06, 1, 1, 0, 1, 0, 18.0, "Low / Smooth", [evt1]))
        assert stats.flush(sess.id) is False
        assert len(stats.query_snapshots(session_id=sess.id)) == 1

        # Wait past flush interval -> automatic periodic flush on next frame.
        time.sleep(0.17)
        evt2 = LineCrossingEvent("main_line", 2, "truck", "outgoing", 5, 0.25, (600.0, 400.0))
        auto_flushed = stats.record_frame(
            sess.id, _make_result(5, 0.25, 2, 1, 1, 1, 1, 42.0, "Medium / Moderate", [evt2])
        )
        assert auto_flushed is True

        snaps = stats.query_snapshots(session_id=sess.id)
        assert len(snaps) == 2
        assert snaps[0].interval_total_counted == 1
        assert snaps[1].interval_total_counted == 1
        assert snaps[1].total_counted == 2
        assert snaps[1].car_count == 1
        assert snaps[1].truck_count == 1

        closed = stats.close_session(sess.id, status="stopped")
        assert closed is not None
        assert closed.status == "stopped"
        assert closed.ended_at is not None
        assert closed.total_counted == 2
        assert closed.peak_density_score == 42.0
    finally:
        engine.dispose()


def test_multi_session_summary_no_double_counting_and_csv_export(tmp_path: Path) -> None:
    engine = create_db_engine(f"sqlite:///{(tmp_path / 'summary.db').as_posix()}")
    init_db(engine)
    stats = StatisticsManager(create_session_factory(engine), flush_interval_sec=60.0)

    try:
        s1 = stats.create_session("Session 1", "sample", "a.mp4", "/a.mp4", "yolov8n", {})
        stats.record_frame(s1.id, _make_result(1, 0.1, 2, 2, 0, 2, 0, 20.0, "Low / Smooth"))
        stats.flush(s1.id)
        stats.record_frame(s1.id, _make_result(2, 0.2, 5, 3, 2, 3, 2, 45.0, "Medium / Moderate"))
        stats.close_session(s1.id, status="completed")

        s2 = stats.create_session("Session 2", "upload", "b.mp4", "/b.mp4", "yolov8s", {})
        stats.record_frame(s2.id, _make_result(1, 0.1, 1, 1, 0, 1, 0, 30.0, "Low / Smooth"))
        stats.flush(s2.id)
        stats.record_frame(s2.id, _make_result(2, 0.2, 3, 2, 1, 2, 1, 70.0, "High / Congested"))
        stats.close_session(s2.id, status="completed")

        # Across both sessions: s1 final total=5 + s2 final total=3 => 8 (never sum of all snapshots).
        all_summary = stats.get_analytics_summary()
        assert all_summary["total_sessions"] == 2
        assert all_summary["total_snapshots"] == 4
        assert all_summary["total_counted"] == 8
        assert all_summary["incoming_count"] == 5
        assert all_summary["outgoing_count"] == 3
        assert all_summary["by_category"] == {"car": 5, "motorcycle": 0, "bus": 0, "truck": 3}
        assert all_summary["peak_density_score"] == 70.0

        dist = {d["condition"]: d["count"] for d in all_summary["condition_distribution"]}
        assert dist == {"Low / Smooth": 2, "Medium / Moderate": 1, "High / Congested": 1}

        # Filter to single session.
        s1_summary = stats.get_analytics_summary(session_id=s1.id)
        assert s1_summary["total_sessions"] == 1
        assert s1_summary["total_counted"] == 5

        # CSV export contains header + all 4 snapshots.
        csv_text = stats.export_csv()
        rows = list(csv.DictReader(io.StringIO(csv_text)))
        assert len(rows) == 4
        assert rows[0]["session_name"] == "Session 1"
        assert rows[-1]["session_name"] == "Session 2"
        assert int(rows[-1]["total_counted"]) == 3

        # Delete session cascades cleanly.
        assert stats.delete_session(s1.id) is True
        assert stats.get_session(s1.id) is None
        assert len(stats.query_snapshots(session_id=s1.id)) == 0
    finally:
        engine.dispose()
