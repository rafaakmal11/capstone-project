from dataclasses import dataclass
import os
from pathlib import Path
import sys
import threading
import time
from urllib.parse import urlsplit, urlunsplit

_NETWORK_FFMPEG_OPTIONS = "rtsp_transport;tcp|stimeout;12000000|rw_timeout;12000000|fflags;nobuffer"
_FFMPEG_ENV_KEY = "OPENCV_FFMPEG_CAPTURE_OPTIONS"
_ffmpeg_env_lock = threading.Lock()

import cv2
import numpy as np

NETWORK_STREAM_SCHEMES: tuple[str, ...] = ("rtsp", "rtsps", "http", "https")


class VideoSourceError(RuntimeError):
    """Raised when a video file, webcam, or network CCTV stream cannot be opened or validated."""


@dataclass(slots=True, frozen=True)
class VideoMetadata:
    source_label: str
    is_live_camera: bool
    width: int
    height: int
    fps: float
    total_frames: int | None
    is_network_stream: bool = False


def is_network_stream_url(raw: str) -> bool:
    cleaned = raw.strip()
    if "://" not in cleaned:
        return False
    scheme = cleaned.split("://", 1)[0].lower()
    return scheme in NETWORK_STREAM_SCHEMES


def validate_and_redact_stream_url(raw: str, strip_credentials_completely: bool = False) -> str:
    cleaned = raw.strip()
    if not cleaned:
        raise VideoSourceError("Stream URL must not be empty")
    if any(ch in cleaned for ch in ("\r", "\n", "\x00", " ")):
        raise VideoSourceError("Stream URL must not contain spaces or control characters")

    parts = urlsplit(cleaned)
    scheme = parts.scheme.lower()
    if scheme not in NETWORK_STREAM_SCHEMES:
        raise VideoSourceError(
            f"Unsupported stream protocol '{parts.scheme or 'none'}'. Use rtsp://, rtsps://, http://, or https://"
        )
    if not parts.hostname:
        raise VideoSourceError("Stream URL must include a valid IP address or hostname")

    try:
        port = parts.port
    except ValueError as exc:
        raise VideoSourceError("Stream URL contains an invalid port number") from exc

    host_str = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    host_port = f"{host_str}:{port}" if port is not None else host_str

    if strip_credentials_completely or (parts.username is None and parts.password is None):
        netloc = host_port
    elif parts.username:
        netloc = f"{parts.username}:***@{host_port}" if parts.password is not None else f"{parts.username}@{host_port}"
    else:
        netloc = f"***@{host_port}"

    return urlunsplit((scheme, netloc, parts.path, parts.query, ""))


def redact_stream_url(raw: str) -> str:
    try:
        return validate_and_redact_stream_url(raw, strip_credentials_completely=False)
    except VideoSourceError:
        return "<invalid-stream-url>"


def summarize_stream_label(raw: str) -> str:
    stripped = validate_and_redact_stream_url(raw, strip_credentials_completely=True)
    parts = urlsplit(stripped)
    base = f"{parts.scheme}://{parts.netloc}{parts.path}"
    return base if len(base) <= 80 else f"{base[:77]}..."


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

    if "://" in raw:
        label = summarize_stream_label(raw)
        return raw, True, label

    file_path = Path(raw)
    if not file_path.exists() or not file_path.is_file():
        raise VideoSourceError(f"Video file does not exist: {file_path}")
    return str(file_path.resolve()), False, file_path.name


class VideoInputManager:
    def __init__(
        self,
        source: int | str | Path,
        loop_file: bool = False,
        stream_timeout_ms: int = 12000,
    ) -> None:
        self._raw_source = source
        self._loop_file = loop_file
        self._stream_timeout_ms = max(1000, int(stream_timeout_ms))
        self._capture: cv2.VideoCapture | None = None
        self._metadata: VideoMetadata | None = None
        self._is_network_stream = False
        self._buffered_probe_frame: np.ndarray | None = None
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

    def _safe_source_display(self) -> str:
        raw = str(self._raw_source).strip()
        if is_network_stream_url(raw):
            return redact_stream_url(raw)
        return raw

    def _open_capture_handle(self, target: int | str, is_camera: bool, is_net: bool) -> cv2.VideoCapture:
        if is_net and isinstance(target, str):
            timeout_params: list[int] = []
            if hasattr(cv2, "CAP_PROP_OPEN_TIMEOUT_MSEC"):
                timeout_params.extend([int(cv2.CAP_PROP_OPEN_TIMEOUT_MSEC), self._stream_timeout_ms])
            if hasattr(cv2, "CAP_PROP_READ_TIMEOUT_MSEC"):
                timeout_params.extend([int(cv2.CAP_PROP_READ_TIMEOUT_MSEC), self._stream_timeout_ms])

            cap: cv2.VideoCapture | None = None
            # The options string applies only while a network stream is being opened, because
            # fflags;nobuffer makes FFmpeg drop the first frame of local files.
            with _ffmpeg_env_lock:
                previous = os.environ.get(_FFMPEG_ENV_KEY)
                os.environ[_FFMPEG_ENV_KEY] = _NETWORK_FFMPEG_OPTIONS
                try:
                    if timeout_params and hasattr(cv2, "CAP_FFMPEG"):
                        try:
                            cap = cv2.VideoCapture(target, cv2.CAP_FFMPEG, timeout_params)
                        except TypeError:
                            cap = None
                    if cap is None or not cap.isOpened():
                        if cap is not None:
                            cap.release()
                        cap = (
                            cv2.VideoCapture(target, cv2.CAP_FFMPEG)
                            if hasattr(cv2, "CAP_FFMPEG")
                            else cv2.VideoCapture(target)
                        )
                finally:
                    if previous is None:
                        os.environ.pop(_FFMPEG_ENV_KEY, None)
                    else:
                        os.environ[_FFMPEG_ENV_KEY] = previous
            if cap.isOpened() and hasattr(cv2, "CAP_PROP_BUFFERSIZE"):
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            return cap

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
            if cap.isOpened() and hasattr(cv2, "CAP_PROP_BUFFERSIZE"):
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            return cap

        return cv2.VideoCapture(target)

    def open(self) -> VideoMetadata:
        self.close()
        target, is_camera, label = parse_video_source(self._raw_source)
        is_net = isinstance(target, str) and is_network_stream_url(target)
        safe_display = self._safe_source_display()

        cap = self._open_capture_handle(target, is_camera=is_camera, is_net=is_net)
        if not cap.isOpened():
            cap.release()
            if is_net:
                raise VideoSourceError(
                    f"Unable to connect to CCTV stream ({safe_display}). Check IP/URL, port, credentials, and network access."
                )
            raise VideoSourceError(f"Unable to open video source: {safe_display}")

        ok, probe_frame = cap.read()
        if not ok or probe_frame is None or probe_frame.size == 0:
            cap.release()
            if is_net:
                raise VideoSourceError(
                    f"Connected to CCTV stream ({safe_display}) but received no decodable video frames."
                )
            raise VideoSourceError(f"Video source opened but produced no decodable frames: {safe_display}")

        height, width = probe_frame.shape[:2]
        raw_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        fps = raw_fps if 1.0 <= raw_fps <= 120.0 else (25.0 if is_net else 30.0)

        total_frames: int | None = None
        if not is_camera:
            count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            total_frames = count if count > 0 else None
            # Rewind file capture after probing frame 0 so consumers receive every frame from the start.
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            self._buffered_probe_frame = None
        else:
            # Reuse the decoded probe frame on the first read() for instant webcam/CCTV response.
            self._buffered_probe_frame = probe_frame

        self._capture = cap
        self._is_network_stream = is_net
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
            is_network_stream=is_net,
        )
        return self._metadata

    def reconnect(self) -> bool:
        if not self._is_network_stream or self._metadata is None:
            return False
        if self._capture is not None:
            self._capture.release()
            self._capture = None
        self._buffered_probe_frame = None

        try:
            target, is_camera, _ = parse_video_source(self._raw_source)
        except VideoSourceError:
            return False

        cap = self._open_capture_handle(target, is_camera=is_camera, is_net=True)
        if not cap.isOpened():
            cap.release()
            return False

        ok, probe_frame = cap.read()
        if not ok or probe_frame is None or probe_frame.size == 0:
            cap.release()
            return False

        self._capture = cap
        self._buffered_probe_frame = probe_frame
        return True

    def read(self) -> tuple[bool, np.ndarray | None, int, float]:
        if self._capture is None or self._metadata is None:
            raise VideoSourceError("Call open() before reading frames")

        if self._buffered_probe_frame is not None:
            frame: np.ndarray | None = self._buffered_probe_frame
            self._buffered_probe_frame = None
            ok = True
        else:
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
            if ts <= self._last_timestamp_sec and self._frame_index > 1:
                ts = self._last_timestamp_sec + 0.001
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
        self._buffered_probe_frame = None
        if self._capture is not None:
            self._capture.release()
            self._capture = None

    def __enter__(self) -> "VideoInputManager":
        self.open()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
