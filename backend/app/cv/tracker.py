from collections import deque
import math

import numpy as np
from ultralytics.cfg import get_cfg
from ultralytics.engine.results import Boxes
from ultralytics.trackers.byte_tracker import BYTETracker
from ultralytics.utils.checks import check_yaml

from .types import (
    COCO_CLASS_TO_CATEGORY,
    Detection,
    TrackedVehicle,
    VehicleCategory,
)


class TrackingEngine:
    """Wraps Ultralytics BYTETracker with trajectory history, speed estimation, and class voting."""

    def __init__(
        self,
        conf_threshold: float = 0.30,
        low_conf_floor: float = 0.12,
        track_buffer: int = 30,
        match_thresh: float = 0.80,
        max_trajectory_length: int = 30,
    ) -> None:
        self._conf_threshold = conf_threshold
        self._low_conf_floor = low_conf_floor
        self._track_buffer = track_buffer
        self._match_thresh = match_thresh
        self._max_trajectory_length = max(2, int(max_trajectory_length))

        self._tracker = self._create_tracker()
        self._frame_counter = 0
        self._trajectories: dict[int, deque[tuple[float, float]]] = {}
        self._class_votes: dict[int, dict[VehicleCategory, float]] = {}
        self._motion_histories: dict[int, deque[tuple[float, float, float]]] = {}
        self._last_seen_frame: dict[int, int] = {}

    def _create_tracker(self) -> BYTETracker:
        cfg = get_cfg(check_yaml("bytetrack.yaml"))
        cfg.track_high_thresh = self._conf_threshold
        cfg.new_track_thresh = self._conf_threshold
        cfg.track_low_thresh = min(self._low_conf_floor, self._conf_threshold * 0.5)
        cfg.track_buffer = self._track_buffer
        cfg.match_thresh = self._match_thresh
        return BYTETracker(args=cfg)

    def update_config(
        self,
        conf_threshold: float,
        max_trajectory_length: int | None = None,
    ) -> None:
        self._conf_threshold = conf_threshold
        self._tracker.args.track_high_thresh = conf_threshold
        self._tracker.args.new_track_thresh = conf_threshold
        self._tracker.args.track_low_thresh = min(self._low_conf_floor, conf_threshold * 0.5)

        if max_trajectory_length is not None:
            new_len = max(2, int(max_trajectory_length))
            if new_len != self._max_trajectory_length:
                self._max_trajectory_length = new_len
                self._trajectories = {
                    tid: deque(traj, maxlen=new_len)
                    for tid, traj in self._trajectories.items()
                }

    def reset(self) -> None:
        self._tracker.reset()
        self._tracker = self._create_tracker()
        self._frame_counter = 0
        self._trajectories.clear()
        self._class_votes.clear()
        self._motion_histories.clear()
        self._last_seen_frame.clear()

    def update(
        self,
        detections: list[Detection],
        frame_shape: tuple[int, int],
        timestamp_sec: float,
    ) -> list[TrackedVehicle]:
        frame_height, frame_width = frame_shape
        self._frame_counter += 1

        if detections:
            det_array = np.array(
                [
                    [
                        d.bbox_xyxy[0],
                        d.bbox_xyxy[1],
                        d.bbox_xyxy[2],
                        d.bbox_xyxy[3],
                        d.confidence,
                        float(d.class_id),
                    ]
                    for d in detections
                ],
                dtype=np.float32,
            )
        else:
            det_array = np.empty((0, 6), dtype=np.float32)

        boxes = Boxes(det_array, orig_shape=(frame_height, frame_width)).cpu().numpy()
        tracked_rows = self._tracker.update(boxes)

        results: list[TrackedVehicle] = []
        if tracked_rows is not None and len(tracked_rows) > 0:
            for row in tracked_rows:
                x1 = float(row[0])
                y1 = float(row[1])
                x2 = float(row[2])
                y2 = float(row[3])
                track_id = int(row[4])
                score = float(row[5])
                cls_id = int(row[6])

                raw_category = COCO_CLASS_TO_CATEGORY.get(cls_id)
                if raw_category is None:
                    continue

                anchor_x = (x1 + x2) * 0.5
                anchor_y = y2
                anchor_xy = (anchor_x, anchor_y)

                traj = self._trajectories.get(track_id)
                if traj is None:
                    traj = deque(maxlen=self._max_trajectory_length)
                    self._trajectories[track_id] = traj
                traj.append(anchor_xy)

                votes = self._class_votes.get(track_id)
                if votes is None:
                    votes = {}
                    self._class_votes[track_id] = votes
                votes[raw_category] = votes.get(raw_category, 0.0) + score
                stabilized_category = max(
                    votes.items(),
                    key=lambda item: (item[1], 1 if item[0] == raw_category else 0),
                )[0]

                motion = self._motion_histories.get(track_id)
                if motion is None:
                    motion = deque(maxlen=12)
                    self._motion_histories[track_id] = motion
                elif motion and timestamp_sec < motion[-1][0]:
                    motion.clear()

                motion.append(
                    (
                        timestamp_sec,
                        anchor_x / float(max(1, frame_width)),
                        anchor_y / float(max(1, frame_height)),
                    )
                )

                speed_norm: float | None = None
                if len(motion) >= 2:
                    t_old, x_old, y_old = motion[0]
                    t_now, x_now, y_now = motion[-1]
                    dt = t_now - t_old
                    if dt >= 0.08:
                        speed_norm = math.hypot(x_now - x_old, y_now - y_old) / dt

                self._last_seen_frame[track_id] = self._frame_counter

                results.append(
                    TrackedVehicle(
                        track_id=track_id,
                        bbox_xyxy=(x1, y1, x2, y2),
                        confidence=score,
                        category=stabilized_category,
                        raw_category=raw_category,
                        anchor_xy=anchor_xy,
                        trajectory=tuple(traj),
                        in_roi=False,
                        speed_norm_per_sec=speed_norm,
                    )
                )

        evict_after = self._track_buffer * 3
        stale_ids = [
            tid
            for tid, last_f in self._last_seen_frame.items()
            if (self._frame_counter - last_f) > evict_after
        ]
        for tid in stale_ids:
            self._last_seen_frame.pop(tid, None)
            self._trajectories.pop(tid, None)
            self._class_votes.pop(tid, None)
            self._motion_histories.pop(tid, None)

        results.sort(key=lambda item: item.track_id)
        return results
