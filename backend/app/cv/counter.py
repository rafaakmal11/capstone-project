from .types import (
    CountingSnapshot,
    CountingZoneConfig,
    TrackedVehicle,
    VehicleCategory,
    ZoneEntryEvent,
    empty_category_counts,
)


class CountingEngine:
    """Counts each tracked vehicle once, the first time its anchor point is inside the scan box."""

    def __init__(self, config: CountingZoneConfig | None = None) -> None:
        self._config = config or CountingZoneConfig()
        self._last_seen_frame: dict[int, int] = {}
        self._counted_keys: set[tuple[int, str]] = set()
        self._total_counted = 0
        self._by_category: dict[VehicleCategory, int] = empty_category_counts()

    @property
    def config(self) -> CountingZoneConfig:
        return self._config

    def update_config(self, new_config: CountingZoneConfig, reset_counts: bool = False) -> None:
        self._config = new_config
        if reset_counts:
            self.reset()

    def reset(self) -> None:
        self._last_seen_frame.clear()
        self._counted_keys.clear()
        self._total_counted = 0
        self._by_category = empty_category_counts()

    def snapshot(self) -> CountingSnapshot:
        return CountingSnapshot(
            total_counted=self._total_counted,
            by_category=dict(self._by_category),
        )

    def update(
        self,
        vehicles: list[TrackedVehicle],
        frame_width: int,
        frame_height: int,
        frame_index: int,
        timestamp_sec: float,
    ) -> tuple[list[ZoneEntryEvent], CountingSnapshot]:
        cfg = self._config
        left, right = cfg.x1 * frame_width, cfg.x2 * frame_width
        top, bottom = cfg.y1 * frame_height, cfg.y2 * frame_height

        new_events: list[ZoneEntryEvent] = []
        for vehicle in vehicles:
            track_id = vehicle.track_id
            self._last_seen_frame[track_id] = frame_index
            ax, ay = vehicle.anchor_xy
            if not (left <= ax <= right and top <= ay <= bottom):
                continue

            key = (track_id, cfg.zone_id)
            if key in self._counted_keys:
                continue
            self._counted_keys.add(key)
            self._total_counted += 1
            self._by_category[vehicle.category] += 1
            new_events.append(
                ZoneEntryEvent(
                    zone_id=cfg.zone_id,
                    track_id=track_id,
                    category=vehicle.category,
                    frame_index=frame_index,
                    timestamp_sec=timestamp_sec,
                    entry_xy=(ax, ay),
                )
            )

        return new_events, self.snapshot()
