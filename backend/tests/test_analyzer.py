from app.cv.analyzer import TrafficAnalysisEngine
from app.cv.types import DensityAndClassificationConfig, ROIConfig, TrackedVehicle


def _veh(
    track_id: int,
    bbox: tuple[float, float, float, float],
    speed: float | None = 0.15,
) -> TrackedVehicle:
    x1, y1, x2, y2 = bbox
    return TrackedVehicle(
        track_id=track_id,
        bbox_xyxy=bbox,
        confidence=0.90,
        category="car",
        raw_category="car",
        anchor_xy=((x1 + x2) / 2.0, y2),
        trajectory=(((x1 + x2) / 2.0, y2),),
        speed_norm_per_sec=speed,
    )


def test_roi_filtering_and_overlapping_occupancy_cap() -> None:
    roi = ROIConfig(
        polygon=[(0.2, 0.2), (0.8, 0.2), (0.8, 0.8), (0.2, 0.8)],
        capacity_vehicles=10,
        saturation_occupancy=0.50,
    )
    engine = TrafficAnalysisEngine(roi_config=roi)

    # Overlapping boxes inside ROI plus one box outside ROI on a 1000x1000 frame.
    vehicles = [
        _veh(1, (200, 200, 800, 800)),  # anchor (500, 800) inside ROI, covers full ROI
        _veh(2, (200, 200, 800, 800)),  # exact overlap should not double-count area
        _veh(3, (10, 10, 100, 100)),    # outside ROI
    ]
    updated, snap = engine.update(vehicles, frame_width=1000, frame_height=1000, timestamp_sec=1.0)
    in_roi_flags = {v.track_id: v.in_roi for v in updated}
    assert in_roi_flags == {1: True, 2: True, 3: False}
    assert snap.vehicles_in_roi == 2
    assert 0.95 <= snap.roi_occupancy_ratio <= 1.0


def test_ema_rolling_smoothing_and_hysteresis() -> None:
    roi = ROIConfig(
        polygon=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
        capacity_vehicles=10,
        saturation_occupancy=0.50,
    )
    cfg = DensityAndClassificationConfig(
        ema_alpha=0.25,
        rolling_window_seconds=2.0,
        medium_threshold=35.0,
        high_threshold=65.0,
        hysteresis=3.0,
        enable_speed_congestion_boost=False,
    )
    engine = TrafficAnalysisEngine(roi_config=roi, analysis_config=cfg)

    # Start in Low / Smooth with empty road.
    _, snap = engine.update([], 1000, 1000, 0.0)
    assert snap.traffic_condition == "Low / Smooth"
    assert snap.raw_density_score == 0.0

    # Single-frame spike should be damped by EMA + rolling window rather than jumping straight to High.
    heavy = [_veh(i, (i * 80, 100, i * 80 + 180, 700)) for i in range(10)]
    _, spike_snap = engine.update(heavy, 1000, 1000, 0.5)
    assert spike_snap.raw_density_score > 90.0
    assert spike_snap.smoothed_density_score < 30.0
    assert spike_snap.traffic_condition == "Low / Smooth"

    # Sustained congestion drives rolling density over High threshold.
    ts = 1.0
    for _ in range(25):
        _, snap = engine.update(heavy, 1000, 1000, ts)
        ts += 0.2
    assert snap.rolling_density_score >= 65.0
    assert snap.traffic_condition == "High / Congested"

    # Dropping slightly into hysteresis band [62.0, 65.0) must stay High / Congested.
    assert engine._classify_with_hysteresis(63.5) == "High / Congested"
    assert engine._classify_with_hysteresis(61.5) == "Medium / Moderate"
    assert engine._classify_with_hysteresis(33.0) == "Medium / Moderate"
    assert engine._classify_with_hysteresis(31.5) == "Low / Smooth"


def test_speed_congestion_boost_increases_raw_density_when_stopped() -> None:
    roi = ROIConfig(
        polygon=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
        capacity_vehicles=10,
        saturation_occupancy=0.60,
    )
    cfg = DensityAndClassificationConfig(
        enable_speed_congestion_boost=True,
        min_vehicles_for_speed_boost=4,
        stationary_speed_norm_per_sec=0.035,
        max_speed_congestion_boost=12.0,
    )

    moving_engine = TrafficAnalysisEngine(roi_config=roi, analysis_config=cfg)
    stopped_engine = TrafficAnalysisEngine(roi_config=roi, analysis_config=cfg)

    moving = [_veh(i, (i * 100, 200, i * 100 + 80, 350), speed=0.20) for i in range(5)]
    stopped = [_veh(i, (i * 100, 200, i * 100 + 80, 350), speed=0.0) for i in range(5)]

    _, snap_moving = moving_engine.update(moving, 1000, 1000, 1.0)
    _, snap_stopped = stopped_engine.update(stopped, 1000, 1000, 1.0)
    assert snap_stopped.raw_density_score == round(snap_moving.raw_density_score + 12.0, 2)
