from pathlib import Path

import cv2
import numpy as np
import pytest

from app.cv.video_input import VideoInputManager, VideoSourceError, parse_video_source


def _make_sample_mp4(path: Path, frame_count: int = 8, width: int = 160, height: int = 120, fps: float = 20.0) -> None:
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(path), fourcc, fps, (width, height))
    assert writer.isOpened()
    try:
        for idx in range(frame_count):
            frame = np.full((height, width, 3), idx * 20 % 255, dtype=np.uint8)
            writer.write(frame)
    finally:
        writer.release()


def test_parse_video_source_variants(tmp_path: Path) -> None:
    video_file = tmp_path / "clip.mp4"
    _make_sample_mp4(video_file)

    target, is_cam, label = parse_video_source(0)
    assert target == 0 and is_cam is True and label == "webcam:0"

    target, is_cam, label = parse_video_source("webcam:2")
    assert target == 2 and is_cam is True and label == "webcam:2"

    target, is_cam, label = parse_video_source(video_file)
    assert target == str(video_file.resolve()) and is_cam is False and label == "clip.mp4"

    with pytest.raises(VideoSourceError):
        parse_video_source(-1)

    with pytest.raises(VideoSourceError):
        parse_video_source("webcam:abc")

    with pytest.raises(VideoSourceError):
        parse_video_source(tmp_path / "missing.mp4")


def test_video_input_read_loop_and_switch(tmp_path: Path) -> None:
    clip_a = tmp_path / "a.mp4"
    clip_b = tmp_path / "b.mp4"
    _make_sample_mp4(clip_a, frame_count=4, width=160, height=120, fps=20.0)
    _make_sample_mp4(clip_b, frame_count=3, width=320, height=240, fps=15.0)

    with VideoInputManager(clip_a, loop_file=False) as mgr:
        meta = mgr.metadata
        assert meta.width == 160
        assert meta.height == 120
        assert not meta.is_live_camera

        read_frames = 0
        last_ts = -1.0
        while True:
            ok, frame, fidx, ts = mgr.read()
            if not ok:
                break
            assert frame is not None
            assert fidx == read_frames + 1
            assert ts > last_ts
            last_ts = ts
            read_frames += 1
        assert read_frames == 4

        meta_b = mgr.switch_source(clip_b, loop_file=True)
        assert meta_b.width == 320
        assert meta_b.height == 240
        timestamps = []
        for _ in range(7):
            ok, frame, _, ts = mgr.read()
            assert ok and frame is not None
            timestamps.append(ts)
        assert all(b > a for a, b in zip(timestamps, timestamps[1:]))

    assert not mgr.is_opened


def test_video_input_invalid_file_raises(tmp_path: Path) -> None:
    bad_file = tmp_path / "corrupt.mp4"
    bad_file.write_bytes(b"not a valid video")

    mgr = VideoInputManager(bad_file)
    with pytest.raises(VideoSourceError):
        mgr.open()
    assert not mgr.is_opened
