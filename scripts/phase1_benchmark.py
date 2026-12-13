import argparse
import json
import os
import time
from collections import Counter
from pathlib import Path

os.environ["YOLO_AUTOINSTALL"] = "False"
os.environ.setdefault("YOLO_CONFIG_DIR", str(Path(__file__).resolve().parent / "benchmark_cache"))

import cv2
import numpy as np
import onnxruntime as ort
import torch
from ultralytics import YOLO
from ultralytics.nn.tasks import torch_safe_load

# COCO class IDs corresponding to car, motorcycle, bus, and truck.
COCO_VEHICLE_CLASSES = [2, 3, 5, 7]


def inspect_checkpoint(pt_path: Path) -> dict:
    ckpt, _ = torch_safe_load(str(pt_path))
    train_args = ckpt.get("train_args", {})
    model_obj = ckpt.get("model")
    names = getattr(model_obj, "names", ckpt.get("names"))
    return {
        "epoch": ckpt.get("epoch"),
        "best_fitness": float(ckpt["best_fitness"]) if ckpt.get("best_fitness") is not None else None,
        "date": ckpt.get("date"),
        "version": ckpt.get("version"),
        "names": names,
        "train_args_subset": {
            k: train_args.get(k)
            for k in ["model", "data", "epochs", "batch", "imgsz", "optimizer", "lr0", "single_cls"]
            if k in train_args
        },
    }


def load_frames(video_path: Path, max_frames: int = 150) -> tuple[list[np.ndarray], dict]:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise FileNotFoundError(f"Cannot open video source: {video_path}")
    meta = {
        "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
        "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
        "fps": round(cap.get(cv2.CAP_PROP_FPS), 2),
        "total_frames": int(cap.get(cv2.CAP_PROP_FRAME_COUNT)),
    }
    frames = []
    while len(frames) < max_frames:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()
    return frames, meta


def benchmark_pipeline(
    label: str,
    model_path: str,
    frames: list[np.ndarray],
    imgsz: int = 640,
    conf: float = 0.30,
    classes: list[int] | None = None,
    use_bytetrack: bool = False,
    use_directml: bool = False,
    warmup: int = 6,
) -> dict:
    orig_session = ort.InferenceSession
    if use_directml and "DmlExecutionProvider" in ort.get_available_providers():
        # Force Ultralytics AutoBackend to attach DirectML when loading ONNX weights on Windows.
        ort.InferenceSession = lambda *a, **kw: orig_session(
            *a, **{**kw, "providers": ["DmlExecutionProvider", "CPUExecutionProvider"]}
        )
    try:
        model = YOLO(model_path, task="detect")
        names = model.names

        for i in range(min(warmup, len(frames))):
            if use_bytetrack:
                model.track(
                    frames[i], imgsz=imgsz, conf=conf, classes=classes,
                    tracker="bytetrack.yaml", persist=True, verbose=False
                )
            else:
                model.predict(frames[i], imgsz=imgsz, conf=conf, classes=classes, verbose=False)

        if use_bytetrack and getattr(model, "predictor", None) is not None:
            model.predictor.trackers = []

        latencies_ms = []
        class_totals = Counter()
        total_detections = 0
        unique_track_ids = set()

        for frame in frames:
            t0 = time.perf_counter()
            if use_bytetrack:
                res = model.track(
                    frame, imgsz=imgsz, conf=conf, classes=classes,
                    tracker="bytetrack.yaml", persist=True, verbose=False
                )[0]
            else:
                res = model.predict(frame, imgsz=imgsz, conf=conf, classes=classes, verbose=False)[0]
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)

            boxes = res.boxes
            n = len(boxes)
            total_detections += n
            cls_list = boxes.cls.int().tolist() if n > 0 else []
            id_list = boxes.id.int().tolist() if (use_bytetrack and boxes.id is not None) else []
            for idx, cid in enumerate(cls_list):
                class_totals[names[cid]] += 1
                if idx < len(id_list):
                    unique_track_ids.add(id_list[idx])
    finally:
        ort.InferenceSession = orig_session

    lat_sorted = sorted(latencies_ms)
    mean_ms = sum(latencies_ms) / len(latencies_ms)
    return {
        "label": label,
        "imgsz": imgsz,
        "conf": conf,
        "frames_tested": len(frames),
        "mean_latency_ms": round(mean_ms, 2),
        "p50_latency_ms": round(lat_sorted[len(lat_sorted) // 2], 2),
        "p95_latency_ms": round(lat_sorted[int(len(lat_sorted) * 0.95)], 2),
        "effective_fps": round(1000.0 / mean_ms, 2),
        "avg_detections_per_frame": round(total_detections / len(frames), 2),
        "detections_by_class": dict(class_totals),
        "unique_tracked_ids": len(unique_track_ids) if use_bytetrack else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Phase 1 YOLOv8 baseline traffic benchmark.")
    parser.add_argument("--video", type=Path, required=True, help="Path to input traffic MP4 video.")
    parser.add_argument("--ref-pt", type=Path, required=False, help="Optional path to reference best.pt.")
    parser.add_argument("--weights-dir", type=Path, default=Path("scripts/benchmark_cache"))
    parser.add_argument("--frames", type=int, default=150)
    args = parser.parse_args()

    args.weights_dir.mkdir(parents=True, exist_ok=True)
    frames, video_meta = load_frames(args.video, max_frames=args.frames)

    runs = []
    ckpt_info = None
    if args.ref_pt and args.ref_pt.exists():
        ckpt_info = inspect_checkpoint(args.ref_pt)
        runs.append(benchmark_pipeline("Reference best.pt (CPU, 640)", str(args.ref_pt), frames))

    n_pt = str(args.weights_dir / "yolov8n.pt")
    n_onnx = str(YOLO(n_pt).export(format="onnx", imgsz=640))
    runs.append(benchmark_pipeline("COCO yolov8n.pt + ByteTrack (CPU, 640)", n_pt, frames, classes=COCO_VEHICLE_CLASSES, use_bytetrack=True))
    if "DmlExecutionProvider" in ort.get_available_providers():
        runs.append(benchmark_pipeline("COCO yolov8n.onnx + ByteTrack (DirectML GPU, 640)", n_onnx, frames, classes=COCO_VEHICLE_CLASSES, use_bytetrack=True, use_directml=True))

    report = {
        "torch_version": torch.__version__,
        "ort_providers": ort.get_available_providers(),
        "video_metadata": video_meta,
        "reference_checkpoint": ckpt_info,
        "benchmarks": runs,
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
