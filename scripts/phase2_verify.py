import argparse
from collections import Counter
import json
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import cv2

from app.cv.pipeline_worker import TrafficPipeline
from app.cv.types import (
    CountingLineConfig,
    DetectionConfig,
    PipelineConfig,
    ROIConfig,
    VEHICLE_CATEGORIES,
)
from app.cv.video_input import VideoInputManager


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Verify Phase 2 CV pipeline on a traffic video.")
    parser.add_argument("--video", type=Path, required=True, help="Path to input video file.")
    parser.add_argument("--preset", choices=["yolov8n", "yolov8s"], default="yolov8n")
    parser.add_argument("--conf", type=float, default=0.30)
    parser.add_argument("--imgsz", type=int, choices=[320, 480, 640, 960], default=640)
    parser.add_argument("--stride", type=int, default=1)
    parser.add_argument("--max-frames", type=int, default=0, help="0 processes the full video.")
    parser.add_argument("--line-y", type=float, default=0.62, help="Normalized Y for horizontal counting line.")
    parser.add_argument("--save-video", type=Path, default=None, help="Optional path to save annotated MP4.")
    parser.add_argument(
        "--save-keyframes-dir",
        type=Path,
        default=None,
        help="Optional directory to save annotated JPEG keyframes.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    cfg = PipelineConfig(
        detection=DetectionConfig(
            model_name=args.preset,
            conf_threshold=args.conf,
            imgsz=args.imgsz,
            frame_stride=args.stride,
        ),
        counting_line=CountingLineConfig(
            line_id="main_line",
            p1=(0.06, args.line_y),
            p2=(0.94, args.line_y),
        ),
        roi=ROIConfig(
            polygon=[(0.06, 0.34), (0.94, 0.34), (0.98, 0.94), (0.02, 0.94)],
        ),
    )

    pipeline = TrafficPipeline(config=cfg, auto_download=True, draw_hud=True)
    writer: cv2.VideoWriter | None = None

    if args.save_keyframes_dir is not None:
        args.save_keyframes_dir.mkdir(parents=True, exist_ok=True)

    latencies_ms: list[float] = []
    unique_ids_by_cat: dict[str, set[int]] = {cat: set() for cat in VEHICLE_CATEGORIES}
    all_unique_ids: set[int] = set()
    condition_counts: Counter[str] = Counter()
    occupancy_values: list[float] = []
    smoothed_density_values: list[float] = []
    rolling_density_values: list[float] = []
    max_detected_in_frame = 0
    last_result = None

    with VideoInputManager(args.video, loop_file=False) as video_mgr:
        meta = video_mgr.metadata
        if args.save_video is not None:
            args.save_video.parent.mkdir(parents=True, exist_ok=True)
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")
            writer = cv2.VideoWriter(str(args.save_video), fourcc, meta.fps, (meta.width, meta.height))

        try:
            keyframe_indices = {1, 60, 150, 300}
            frames_processed = 0
            while True:
                if args.max_frames > 0 and frames_processed >= args.max_frames:
                    break
                ok, frame, frame_index, ts = video_mgr.read()
                if not ok or frame is None:
                    break

                need_render = (writer is not None) or (
                    args.save_keyframes_dir is not None and frame_index in keyframe_indices
                )
                result, annotated = pipeline.process_frame(
                    frame=frame,
                    frame_index=frame_index,
                    timestamp_sec=ts,
                    annotate=need_render,
                )
                frames_processed += 1
                last_result = result

                if result.inference_ran:
                    latencies_ms.append(result.inference_latency_ms)

                max_detected_in_frame = max(max_detected_in_frame, result.current_detected_count)
                for veh in result.vehicles:
                    all_unique_ids.add(veh.track_id)
                    unique_ids_by_cat[veh.category].add(veh.track_id)

                condition_counts[result.traffic.traffic_condition] += 1
                occupancy_values.append(result.traffic.roi_occupancy_ratio)
                smoothed_density_values.append(result.traffic.smoothed_density_score)
                rolling_density_values.append(result.traffic.rolling_density_score)

                if annotated is not None:
                    if writer is not None:
                        writer.write(annotated)
                    if args.save_keyframes_dir is not None and frame_index in keyframe_indices:
                        out_img = args.save_keyframes_dir / f"{args.video.stem}_{args.preset}_f{frame_index:04d}.jpg"
                        cv2.imwrite(str(out_img), annotated)
        finally:
            if writer is not None:
                writer.release()

    # Drop the first warmup latency from steady-state stats if multiple inference frames ran.
    steady_lat = latencies_ms[1:] if len(latencies_ms) > 1 else latencies_ms
    sorted_lat = sorted(steady_lat)
    mean_lat = sum(steady_lat) / len(steady_lat) if steady_lat else 0.0
    p50_lat = sorted_lat[len(sorted_lat) // 2] if sorted_lat else 0.0
    p95_lat = sorted_lat[int(len(sorted_lat) * 0.95)] if sorted_lat else 0.0

    report = {
        "video": str(args.video),
        "video_metadata": {
            "width": meta.width,
            "height": meta.height,
            "fps": meta.fps,
            "total_frames": meta.total_frames,
        },
        "frames_processed": frames_processed,
        "preset": args.preset,
        "imgsz": args.imgsz,
        "conf": args.conf,
        "stride": args.stride,
        "active_provider": pipeline.active_provider,
        "performance": {
            "inference_frames": len(latencies_ms),
            "mean_latency_ms": round(mean_lat, 2),
            "p50_latency_ms": round(p50_lat, 2),
            "p95_latency_ms": round(p95_lat, 2),
            "effective_inference_fps": round(1000.0 / mean_lat, 2) if mean_lat > 0.0 else 0.0,
        },
        "tracking": {
            "max_detected_in_frame": max_detected_in_frame,
            "unique_tracked_ids": len(all_unique_ids),
            "unique_ids_by_category": {k: len(v) for k, v in unique_ids_by_cat.items()},
        },
        "counting": {
            "total_counted": last_result.counts.total_counted if last_result else 0,
            "incoming_count": last_result.counts.incoming_count if last_result else 0,
            "outgoing_count": last_result.counts.outgoing_count if last_result else 0,
            "by_category": last_result.counts.by_category if last_result else {},
            "incoming_by_category": last_result.counts.incoming_by_category if last_result else {},
            "outgoing_by_category": last_result.counts.outgoing_by_category if last_result else {},
        },
        "traffic_analysis": {
            "occupancy_min": round(min(occupancy_values), 4) if occupancy_values else 0.0,
            "occupancy_max": round(max(occupancy_values), 4) if occupancy_values else 0.0,
            "smoothed_density_min": round(min(smoothed_density_values), 2) if smoothed_density_values else 0.0,
            "smoothed_density_max": round(max(smoothed_density_values), 2) if smoothed_density_values else 0.0,
            "rolling_density_min": round(min(rolling_density_values), 2) if rolling_density_values else 0.0,
            "rolling_density_max": round(max(rolling_density_values), 2) if rolling_density_values else 0.0,
            "condition_frame_distribution": dict(condition_counts),
        },
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
