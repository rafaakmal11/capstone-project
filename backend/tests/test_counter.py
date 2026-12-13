from app.cv.counter import CountingEngine
from app.cv.types import CountingLineConfig, TrackedVehicle, VehicleCategory


def _vehicle(
    track_id: int,
    anchor_x: float,
    anchor_y: float,
    category: VehicleCategory = "car",
    trajectory: tuple[tuple[float, float], ...] = (),
) -> TrackedVehicle:
    return TrackedVehicle(
        track_id=track_id,
        bbox_xyxy=(anchor_x - 20.0, anchor_y - 30.0, anchor_x + 20.0, anchor_y),
        confidence=0.90,
        category=category,
        raw_category=category,
        anchor_xy=(anchor_x, anchor_y),
        trajectory=trajectory if trajectory else ((anchor_x, anchor_y),),
    )


def test_incoming_and_outgoing_crossings() -> None:
    line = CountingLineConfig(line_id="l1", p1=(0.1, 0.5), p2=(0.9, 0.5), invert_direction=False)
    engine = CountingEngine(line)

    # Frame 1: track 1 above line (y=400), track 2 below line (y=600) on 1000x1000 frame.
    events, snap = engine.update(
        [_vehicle(1, 500, 400, "car"), _vehicle(2, 600, 600, "truck")],
        frame_width=1000,
        frame_height=1000,
        frame_index=1,
        timestamp_sec=0.03,
    )
    assert events == []
    assert snap.total_counted == 0

    # Frame 2: track 1 crosses downward (incoming), track 2 crosses upward (outgoing).
    events, snap = engine.update(
        [_vehicle(1, 500, 560, "car"), _vehicle(2, 600, 440, "truck")],
        frame_width=1000,
        frame_height=1000,
        frame_index=2,
        timestamp_sec=0.06,
    )
    assert len(events) == 2
    by_id = {e.track_id: e for e in events}
    assert by_id[1].direction == "incoming"
    assert by_id[1].category == "car"
    assert by_id[2].direction == "outgoing"
    assert by_id[2].category == "truck"
    assert snap.total_counted == 2
    assert snap.incoming_count == 1
    assert snap.outgoing_count == 1
    assert snap.by_category["car"] == 1
    assert snap.by_category["truck"] == 1
    assert snap.incoming_by_category["car"] == 1
    assert snap.outgoing_by_category["truck"] == 1


def test_invert_direction_and_duplicate_jitter_prevention() -> None:
    line = CountingLineConfig(line_id="main", p1=(0.0, 0.5), p2=(1.0, 0.5), invert_direction=True)
    engine = CountingEngine(line)

    # Move downward across line -> inverted to "outgoing".
    engine.update([_vehicle(7, 500, 450, "bus")], 1000, 1000, 1, 0.1)
    events, snap = engine.update([_vehicle(7, 500, 550, "bus")], 1000, 1000, 2, 0.2)
    assert len(events) == 1
    assert events[0].direction == "outgoing"

    # Jitter back across line ("incoming") and then cross downward ("outgoing") again:
    # same (track_id, line_id, outgoing) must not be counted twice.
    engine.update([_vehicle(7, 500, 480, "bus")], 1000, 1000, 3, 0.3)
    events_repeat, snap = engine.update([_vehicle(7, 500, 530, "bus")], 1000, 1000, 4, 0.4)
    assert events_repeat == []
    assert snap.outgoing_count == 1
    assert snap.incoming_count == 1
    assert snap.total_counted == 2

    engine.reset()
    assert engine.snapshot().total_counted == 0


def test_non_intersecting_collinear_and_boundary_touch() -> None:
    # Line only spans x in [300, 700] at y=500.
    line = CountingLineConfig(line_id="short", p1=(0.3, 0.5), p2=(0.7, 0.5))
    engine = CountingEngine(line)

    # Track 1 crosses y=500 at x=150 (outside segment): must not count.
    engine.update([_vehicle(1, 150, 400)], 1000, 1000, 1, 0.1)
    events, _ = engine.update([_vehicle(1, 150, 600)], 1000, 1000, 2, 0.2)
    assert events == []

    # Track 2 moves collinearly along y=500: must not count.
    engine.update([_vehicle(2, 350, 500)], 1000, 1000, 1, 0.1)
    events, _ = engine.update([_vehicle(2, 650, 500)], 1000, 1000, 2, 0.2)
    assert events == []

    # Track 3 lands exactly on line (u=1.0), then continues past it on the next frame: counts once.
    engine.update([_vehicle(3, 500, 450, "motorcycle")], 1000, 1000, 1, 0.1)
    e_touch, _ = engine.update([_vehicle(3, 500, 500, "motorcycle")], 1000, 1000, 2, 0.2)
    assert e_touch == []
    e_pass, snap = engine.update([_vehicle(3, 500, 540, "motorcycle")], 1000, 1000, 3, 0.3)
    assert len(e_pass) == 1
    assert e_pass[0].direction == "incoming"
    assert snap.by_category["motorcycle"] == 1
