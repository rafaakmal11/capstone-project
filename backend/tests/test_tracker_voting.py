from app.cv.tracker import TrackingEngine
from app.cv.types import CATEGORY_TO_COCO_CLASS, Detection, VehicleCategory


def _det(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    conf: float = 0.85,
    category: VehicleCategory = "car",
) -> Detection:
    return Detection(
        bbox_xyxy=(x1, y1, x2, y2),
        confidence=conf,
        class_id=CATEGORY_TO_COCO_CLASS[category],
        category=category,
    )


def test_tracking_persistent_id_trajectory_cap_and_speed() -> None:
    tracker = TrackingEngine(conf_threshold=0.35, max_trajectory_length=4)
    shape = (720, 1280)

    first_id: int | None = None
    last_tracks = []
    for step in range(6):
        x = 100.0 + step * 25.0
        tracks = tracker.update(
            [_det(x, 300.0, x + 80.0, 360.0, conf=0.88, category="car")],
            frame_shape=shape,
            timestamp_sec=step * 0.05,
        )
        assert len(tracks) == 1
        if first_id is None:
            first_id = tracks[0].track_id
        else:
            assert tracks[0].track_id == first_id
        last_tracks = tracks

    assert len(last_tracks[0].trajectory) == 4
    assert last_tracks[0].speed_norm_per_sec is not None
    assert last_tracks[0].speed_norm_per_sec > 0.0


def test_bytetrack_second_stage_low_conf_and_class_voting() -> None:
    tracker = TrackingEngine(conf_threshold=0.35, low_conf_floor=0.12)
    shape = (720, 1280)

    # Frames 1-3: establish a confident "car" track.
    for step in range(3):
        x = 200.0 + step * 15.0
        tracks = tracker.update(
            [_det(x, 400.0, x + 90.0, 470.0, conf=0.85, category="car")],
            frame_shape=shape,
            timestamp_sec=step * 0.04,
        )
    assert len(tracks) == 1
    tid = tracks[0].track_id
    assert tracks[0].category == "car"

    # Frame 4: confidence drops to 0.16 (below 0.35 high threshold, above 0.12 low floor)
    # and raw class temporarily flips to "truck". ByteTrack keeps track ID and majority vote keeps "car".
    tracks_low = tracker.update(
        [_det(245.0, 400.0, 335.0, 470.0, conf=0.16, category="truck")],
        frame_shape=shape,
        timestamp_sec=0.12,
    )
    assert len(tracks_low) == 1
    assert tracks_low[0].track_id == tid
    assert tracks_low[0].raw_category == "truck"
    assert tracks_low[0].category == "car"

    # Frame 5: full recovery.
    tracks_rec = tracker.update(
        [_det(260.0, 400.0, 350.0, 470.0, conf=0.84, category="car")],
        frame_shape=shape,
        timestamp_sec=0.16,
    )
    assert len(tracks_rec) == 1
    assert tracks_rec[0].track_id == tid
    assert tracks_rec[0].category == "car"

    tracker.reset()
    tracks_after_reset = tracker.update(
        [_det(260.0, 400.0, 350.0, 470.0, conf=0.84, category="bus")],
        frame_shape=shape,
        timestamp_sec=0.0,
    )
    assert len(tracks_after_reset) == 1
    assert tracks_after_reset[0].track_id == 1
    assert tracks_after_reset[0].category == "bus"
