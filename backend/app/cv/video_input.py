from dataclasses import dataclass
from pathlib import Path
import sys
import time
import cv2
import numpy as np


class VideoSourceError(RuntimeError):
    """Raised when a video file or camera stream cannot be opened or validated."""


@dataclass(slots=True, frozen=True)
class VideoMetadata:
    source_label: str
    is_live_camera: bool
    width: int
    height: int
    fps: float
    total_frames: int | None


def parse_video_source(source: int | str | Path) -> tuple[int | str, bool, str]:
    if isinstance(source, int):
        if source < 0:
            raise VideoSourceError(f"Camera index must be non-negative, got {source}")
        return source, True, f"webcam:{source}"

    raw = str(source).strip()
    if not raw:
        raise VideoSourceError("Video source must not be empty")

    if raw.isdigit():
        idx = int(raw)
        return idx, True, f"webcam:{idx}"

    if raw.lower().startswith("webcam:"):
        suffix = raw.split(":", 1)[1].strip()
        if not suffix.isdigit():
            raise VideoSourceError(f"Invalid webcam source identifier: {raw}")
        idx = int(suffix)
        return idx, True, f"webcam:{idx}"

    file_path = Path(raw)
    if not file_path.exists() or not file_path.is_file():
        raise VideoSourceError(f"Video file does not exist: {file_path}")
    return str(file_path.resolve()), False, file_path.name


class VideoInputManager:
    def __init__(self, source: int | str | Path, loop_file: bool = False) -> None:
        self._raw_source = source
        self._loop_file = loop_file
        self._capture: cv2.VideoCapture | None = None
        self._metadata: VideoMetadata | None = None
        self._frame_index = 0
        self._start_monotonic = 0.0
        self._loop_time_offset = 0.0
        self._last_timestamp_sec = 0.0

    @property
    def is_opened(self) -> bool:
        return self._capture is not None and self._capture.isOpened()

    @property
    def metadata(self) -> VideoMetadata:
        if self._metadata is None:
            raise VideoSourceError("Video source has not been opened yet")
        return self._metadata

    def open(self) -> VideoMetadata:
        self.close()
        target, is_camera, label = parse_video_source(self._raw_source)

        if is_camera and isinstance(target, int):
            if sys.platform == "win32":
                # Prefer DirectShow on Windows webcams to avoid Media Foundation startup hangs.
                cap = cv2.VideoCapture(target, cv2.CAP_DSHOW)
                if not cap.isOpened():
                    cap.release()
                    cap = cv2.VideoCapture(target)
            elif sys.platform == "darwin":
                # Prefer AVFoundation on macOS webcams, falling back to OpenCV default.
                cap = cv2.VideoCapture(target, cv2.CAP_AVFOUNDATION)
                if not cap.isOpened():
                    cap.release()
                    cap = cv2.VideoCapture(target)
            else:
                cap = cv2.VideoCapture(target)
        else:
            cap = cv2.VideoCapture(target)

        if not cap.isOpened():
            cap.release()
            raise VideoSourceError(f"Unable to open video source: {self._raw_source}")

        ok, probe_frame = cap.read()
        if not ok or probe_frame is None or probe_frame.size == 0:
            cap.release()
            raise VideoSourceError(f"Video source opened but produced no decodable frames: {self._raw_source}")

        height, width = probe_frame.shape[:2]
        raw_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        fps = raw_fps if 1.0 <= raw_fps <= 240.0 else 30.0

        total_frames: int | None = None
        if not is_camera:
            count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            total_frames = count if count > 0 else None
            # Rewind file capture after probing frame 0 so consumers receive every frame from the start.
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)

        self._capture = cap
        self._frame_index = 0
        self._start_monotonic = time.monotonic()
        self._loop_time_offset = 0.0
        self._last_timestamp_sec = 0.0
        self._metadata = VideoMetadata(
            source_label=label,
            is_live_camera=is_camera,
            width=width,
            height=height,
            fps=round(fps, 2),
            total_frames=total_frames,
        )
        return self._metadata

    def read(self) -> tuple[bool, np.ndarray | None, int, float]:
        if self._capture is None or self._metadata is None:
            raise VideoSourceError("Call open() before reading frames")

        ok, frame = self._capture.read()
        if not ok or frame is None:
            if not self._metadata.is_live_camera and self._loop_file:
                self._loop_time_offset = self._last_timestamp_sec + (1.0 / self._metadata.fps)
                self._capture.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, frame = self._capture.read()
            if not ok or frame is None:
                return False, None, self._frame_index, self._last_timestamp_sec

        self._frame_index += 1
        if self._metadata.is_live_camera:
            ts = time.monotonic() - self._start_monotonic
        else:
            pos_msec = float(self._capture.get(cv2.CAP_PROP_POS_MSEC) or 0.0)
            rel_ts = (pos_msec / 1000.0) if pos_msec > 0.0 else ((self._frame_index - 1) / self._metadata.fps)
            ts = self._loop_time_offset + rel_ts
            if ts <= self._last_timestamp_sec and self._frame_index > 1:
                ts = self._last_timestamp_sec + (1.0 / self._metadata.fps)

        self._last_timestamp_sec = ts
        return True, frame, self._frame_index, ts

    def switch_source(self, new_source: int | str | Path, loop_file: bool | None = None) -> VideoMetadata:
        self._raw_source = new_source
        if loop_file is not None:
            self._loop_file = loop_file
        return self.open()

    def close(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None

    def __enter__(self) -> "VideoInputManager":
        self.open()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
