import math

from .types import (
    CountingLineConfig,
    CountingSnapshot,
    Direction,
    LineCrossingEvent,
    TrackedVehicle,
    VehicleCategory,
    empty_category_counts,
)


class CountingEngine:
    """Detects directional virtual-line crossings with per-track deduplication."""

    def __init__(self, config: CountingLineConfig | None = None) -> None:
        self._config = config or CountingLineConfig()
        self._prev_anchors: dict[int, tuple[float, float]] = {}
        self._last_seen_frame: dict[int, int] = {}
        self._counted_keys: set[tuple[int, str, Direction]] = set()
        self._total_counted = 0
        self._incoming_count = 0
        self._outgoing_count = 0
        self._by_category: dict[VehicleCategory, int] = empty_category_counts()
        self._incoming_by_category: dict[VehicleCategory, int] = empty_category_counts()
        self._outgoing_by_category: dict[VehicleCategory, int] = empty_category_counts()

    @property
    def config(self) -> CountingLineConfig:
        return self._config

    def update_config(self, new_config: CountingLineConfig, reset_counts: bool = False) -> None:
        self._config = new_config
        if reset_counts:
            self.reset()

    def reset(self) -> None:
        self._prev_anchors.clear()
        self._last_seen_frame.clear()
        self._counted_keys.clear()
        self._total_counted = 0
        self._incoming_count = 0
        self._outgoing_count = 0
        self._by_category = empty_category_counts()
        self._incoming_by_category = empty_category_counts()
        self._outgoing_by_category = empty_category_counts()

    def snapshot(self) -> CountingSnapshot:
        return CountingSnapshot(
            total_counted=self._total_counted,
            incoming_count=self._incoming_count,
            outgoing_count=self._outgoing_count,
            by_category=dict(self._by_category),
            incoming_by_category=dict(self._incoming_by_category),
            outgoing_by_category=dict(self._outgoing_by_category),
        )

    def update(
        self,
        vehicles: list[TrackedVehicle],
        frame_width: int,
        frame_height: int,
        frame_index: int,
        timestamp_sec: float,
    ) -> tuple[list[LineCrossingEvent], CountingSnapshot]:
        ax = self._config.p1[0] * frame_width
        ay = self._config.p1[1] * frame_height
        bx = self._config.p2[0] * frame_width
        by = self._config.p2[1] * frame_height
        lx = bx - ax
        ly = by - ay

        max_jump_px = 0.45 * math.hypot(frame_width, frame_height)
        new_events: list[LineCrossingEvent] = []

        for vehicle in vehicles:
            track_id = vehicle.track_id
            curr = vehicle.anchor_xy
            self._last_seen_frame[track_id] = frame_index

            prev = self._prev_anchors.get(track_id)
            if prev is None:
                if len(vehicle.trajectory) >= 2:
                    prev = vehicle.trajectory[-2]
                else:
                    self._prev_anchors[track_id] = curr
                    continue

            dx = curr[0] - prev[0]
            dy = curr[1] - prev[1]
            if math.hypot(dx, dy) > max_jump_px:
                self._prev_anchors[track_id] = curr
                continue

            denom = lx * dy - ly * dx
            hold_anchor_on_boundary = False
            if abs(denom) >= 1e-9:
                ca_x = prev[0] - ax
                ca_y = prev[1] - ay
                t = (ca_x * dy - ca_y * dx) / denom
                u = (ca_x * ly - ca_y * lx) / denom

                if 0.0 <= t <= 1.0:
                    if abs(u - 1.0) <= 1e-6:
                        # Defer anchor update when ending directly on the line until the next frame resolves direction.
                        hold_anchor_on_boundary = True
                    elif 0.0 < u < 1.0 - 1e-6:
                        direction: Direction = "incoming" if denom > 0.0 else "outgoing"
                        if self._config.invert_direction:
                            direction = "outgoing" if direction == "incoming" else "incoming"

                        dedup_key = (track_id, self._config.line_id, direction)
                        if dedup_key not in self._counted_keys:
                            self._counted_keys.add(dedup_key)
                            self._total_counted += 1
                            self._by_category[vehicle.category] += 1
                            if direction == "incoming":
                                self._incoming_count += 1
                                self._incoming_by_category[vehicle.category] += 1
                            else:
                                self._outgoing_count += 1
                                self._outgoing_by_category[vehicle.category] += 1

                            new_events.append(
                                LineCrossingEvent(
                                    line_id=self._config.line_id,
                                    track_id=track_id,
                                    category=vehicle.category,
                                    direction=direction,
                                    frame_index=frame_index,
                                    timestamp_sec=timestamp_sec,
                                    crossing_xy=(ax + t * lx, ay + t * ly),
                                )
                            )

            if not hold_anchor_on_boundary:
                self._prev_anchors[track_id] = curr

        stale_ids = [
            tid for tid, last_f in self._last_seen_frame.items() if (frame_index - last_f) > 150
        ]
        for tid in stale_ids:
            self._last_seen_frame.pop(tid, None)
            self._prev_anchors.pop(tid, None)

        return new_events, self.snapshot()
