from app.cv.counter import CountingEngine
from app.cv.types import CountingZoneConfig, TrackedVehicle, VehicleCategory


def _vehicle(track_id: int, anchor_x: float, anchor_y: float, category: VehicleCategory = "car") -> TrackedVehicle:
    return TrackedVehicle(
        track_id=track_id,
        bbox_xyxy=(anchor_x - 20.0, anchor_y - 30.0, anchor_x + 20.0, anchor_y),
        confidence=0.90,
        category=category,
        raw_category=category,
        anchor_xy=(anchor_x, anchor_y),
        trajectory=((anchor_x, anchor_y),),
    )


def _engine() -> CountingEngine:
    # Scan box covers x in [300, 700], y in [400, 600] on a 1000x1000 frame.
    return CountingEngine(CountingZoneConfig(zone_id="box", x1=0.3, y1=0.4, x2=0.7, y2=0.6))


def test_vehicle_counted_once_when_it_enters_box_from_any_side() -> None:
    engine = _engine()

    events, snap = engine.update([_vehicle(1, 500, 300, "car"), _vehicle(2, 800, 500, "truck")], 1000, 1000, 1, 0.03)
    assert events == [] and snap.total_counted == 0

    events, snap = engine.update([_vehicle(1, 500, 450, "car"), _vehicle(2, 650, 500, "truck")], 1000, 1000, 2, 0.06)
    assert {e.track_id for e in events} == {1, 2}
    assert snap.total_counted == 2
    assert snap.by_category["car"] == 1 and snap.by_category["truck"] == 1
    assert all(e.zone_id == "box" for e in events)


def test_staying_inside_or_reentering_does_not_count_again() -> None:
    engine = _engine()
    engine.update([_vehicle(7, 500, 450, "bus")], 1000, 1000, 1, 0.1)
    for idx, y in enumerate((460, 500, 700, 450, 520), start=2):
        events, snap = engine.update([_vehicle(7, 500, y, "bus")], 1000, 1000, idx, 0.1 * idx)
        assert events == []
    assert snap.total_counted == 1
    assert snap.by_category["bus"] == 1


def test_vehicles_outside_box_and_box_edges() -> None:
    engine = _engine()
    events, snap = engine.update([_vehicle(1, 150, 500), _vehicle(2, 500, 800), _vehicle(3, 500, 399)], 1000, 1000, 1, 0.1)
    assert events == [] and snap.total_counted == 0

    # Anchor exactly on the box edge counts as inside.
    events, snap = engine.update([_vehicle(4, 300, 400, "motorcycle")], 1000, 1000, 2, 0.2)
    assert len(events) == 1 and snap.by_category["motorcycle"] == 1


def test_reset_and_config_update_and_invalid_box() -> None:
    engine = _engine()
    engine.update([_vehicle(1, 500, 500)], 1000, 1000, 1, 0.1)
    assert engine.snapshot().total_counted == 1

    engine.reset()
    assert engine.snapshot().total_counted == 0
    events, _ = engine.update([_vehicle(1, 500, 500)], 1000, 1000, 2, 0.2)
    assert len(events) == 1

    engine.update_config(CountingZoneConfig(zone_id="box", x1=0.0, y1=0.0, x2=0.1, y2=0.1))
    events, _ = engine.update([_vehicle(9, 500, 500)], 1000, 1000, 3, 0.3)
    assert events == []

    import pytest

    with pytest.raises(ValueError):
        CountingZoneConfig(x1=0.6, x2=0.5)
    with pytest.raises(ValueError):
        CountingZoneConfig(y1=0.5, y2=0.5)
