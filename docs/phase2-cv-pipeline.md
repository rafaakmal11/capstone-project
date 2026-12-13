# Phase 2 Report: Computer Vision Pipeline

## 1. Module Inventory

Phase 2 implements the complete modular computer vision pipeline under `backend/app/cv/`, decoupled from web framework and database concerns:

| Module | Responsibility | Key Symbols |
|--------|---------------|-------------|
| `backend/app/cv/types.py` | Shared configuration dataclasses, immutable frame telemetry types, and COCO vehicle class mapping (`{2: 'car', 3: 'motorcycle', 5: 'bus', 7: 'truck'}`) | `DetectionConfig`, `CountingLineConfig`, `ROIConfig`, `DensityAndClassificationConfig`, `PipelineConfig`, `TrackedVehicle`, `LineCrossingEvent`, `FrameAnalysisResult` |
| `backend/app/cv/video_input.py` | Video file and webcam lifecycle management, platform-aware camera capture (`AVFoundation` on macOS, `DirectShow` on Windows), monotonic timestamps, source switching, and cleanup | `VideoInputManager`, `VideoMetadata`, `VideoSourceError`, `parse_video_source` |
| `backend/app/cv/detector.py` | Pretrained COCO YOLOv8 detector with automatic asset download, strict vehicle class filtering, and hardware provider selection | `DetectionEngine` |
| `backend/app/cv/tracker.py` | Ultralytics `BYTETracker` wrapper with two-stage low-confidence association, bounded trajectory history, confidence-weighted class stabilization, normalized speed estimation, and stale-track eviction | `TrackingEngine` |
| `backend/app/cv/counter.py` | 2D parametric virtual-line crossing detector with directional cross-product classification (`incoming` vs `outgoing`), boundary-touch deferral, and `(track_id, line_id, direction)` deduplication | `CountingEngine` |
| `backend/app/cv/analyzer.py` | Polygon ROI point-in-polygon filtering, cached `320x180` binary mask union occupancy, composite density scoring with optional low-speed congestion boost, EMA + rolling-window smoothing, and 3-tier hysteresis classification | `TrafficAnalysisEngine` |
| `backend/app/cv/annotator.py` | Renders ROI overlay, counting line with `IN`/`OUT` labels and crossing flash, trajectories, bounding boxes, `#ID Category Conf` pills, HUD summary, and JPEG encoding | `FrameAnnotator` |
| `backend/app/cv/pipeline_worker.py` | Composes the CV stages (`TrafficPipeline`) with configurable `frame_stride` and runs capture/inference in a dedicated background thread (`PipelineWorker`) exposing thread-safe `WorkerSnapshot` reads | `TrafficPipeline`, `PipelineWorker`, `WorkerSnapshot`, `WorkerStatus` |
| `backend/app/cv/__init__.py` | Public package exports for CV engines and types | `__all__` |

Supporting files added in Phase 2:
- `backend/requirements.txt` (pinned runtime and test dependencies)
- `backend/tests/` (`conftest.py`, `test_video_input.py`, `test_tracker_voting.py`, `test_counter.py`, `test_analyzer.py`, `test_pipeline_integration.py`)
- `scripts/phase2_verify.py` (CLI benchmark and keyframe verification script)

---

## 2. Key Implementation Decisions

1. **Cross-Platform Accelerator Priority (`DetectionEngine`)**:
   - Selection order: `CUDA` (`cuda:0`) -> `AppleMPS` (`mps`, configurable via `prefer_mps`) -> `DirectML` (`DmlExecutionProvider` ONNX Runtime on Windows, configurable via `prefer_directml`) -> `PyTorchCPU` -> `CPUExecutionProvider` (if only `640` ONNX is present).
   - `PYTORCH_ENABLE_MPS_FALLBACK=1` is set before importing PyTorch, and `_run_yolo` includes a one-time runtime fallback from `mps` to `cpu` if an operator fails on Apple Silicon.

2. **Decoupled ByteTrack + Class Stabilization (`TrackingEngine`)**:
   - Inspecting Ultralytics `8.4.236` (`BYTETracker.__init__` and `BYTETracker.update`) confirmed `BYTETracker(args=cfg)` expects a `Boxes(...).cpu().numpy()` object and returns `(N, 8)` rows `[x1, y1, x2, y2, track_id, score, cls, idx]`.
   - `DetectionEngine.detect_for_tracker()` queries YOLO at `min(conf_threshold, 0.12)` so ByteTrack receives both high-confidence detections (`>= conf_threshold`) and second-stage low-confidence candidates (`(track_low_thresh, conf_threshold)`) to maintain track continuity across brief partial occlusions.
   - Each `track_id` accumulates confidence-weighted category votes across frames so transient single-frame `car`/`truck` label flips do not cause duplicate or misattributed counting.

3. **Exact Line-Crossing Geometry and Deduplication (`CountingEngine`)**:
   - Uses normalized `[0.0, 1.0]` line coordinates scaled dynamically to `(frame_width, frame_height)`.
   - Evaluates parametric 2D segment intersection between line vector `B - A` and track bottom-center displacement `curr - prev`, with `abs(curr - prev) > 0.45 * frame_diagonal` jump rejection and boundary-touch deferral (`abs(u - 1.0) <= 1e-6`) until the subsequent frame resolves direction.
   - Records `(track_id, line_id, direction)` in `_counted_keys` so jitter near the virtual line never double-counts the same vehicle in the same direction.

4. **ROI Mask Union Occupancy, Density Formula, and Condition Classification (`TrafficAnalysisEngine`)**:
   - Rasterizes the ROI polygon and in-ROI vehicle bounding boxes onto a cached `320x180` binary grid to compute union occupancy (`roi_occupancy_ratio <= 1.0`), avoiding overcounting when boxes overlap.
   - Computes raw density score `D_raw` in `[0, 100]` from normalized occupancy (`saturation_occupancy=0.45`, weight `0.60`) and vehicle count (`capacity_vehicles=15`, weight `0.40`), plus an optional low-speed congestion boost (up to `+12.0` when at least `4` vehicles in ROI average under `0.035` normalized units/s).
   - Smooths `D_raw` with an Exponential Moving Average (`ema_alpha=0.20`), averages over a `3.0 s` rolling time window, and classifies into `Low / Smooth`, `Medium / Moderate` (`>= 35.0`), or `High / Congested` (`>= 65.0`) with a `3.0` point downward hysteresis margin.
   - *Disclaimer: Traffic density scores and condition labels are uncalibrated video-analytics indicators for local dashboard monitoring, not official highway-engineering Level of Service (LOS) measurements.*

5. **Thread-Safe Single-Worker Execution (`PipelineWorker`)**:
   - A single background `threading.Thread` owns `VideoInputManager` and `TrafficPipeline`, encoding annotated JPEG buffers and updating an immutable `WorkerSnapshot` under `threading.Lock` so future FastAPI MJPEG/WebSocket endpoints never spawn redundant YOLO sessions or block the event loop.

---

## 3. Automated Test Suite Results

Executed `/Users/user/Documents/USM/capstone/capstone-project/.venv/bin/pytest backend/tests -v` (Python `3.11.18`, `pytest 9.2.0`):

- `backend/tests/test_analyzer.py`: 3 tests (ROI polygon filtering + union occupancy cap under overlapping boxes, EMA/rolling smoothing + hysteresis transitions, stationary speed congestion boost)
- `backend/tests/test_counter.py`: 3 tests (`incoming`/`outgoing` directional crossings, `invert_direction` + duplicate jitter prevention + `reset()`, non-intersecting/collinear/boundary-touch edge cases)
- `backend/tests/test_pipeline_integration.py`: 2 tests (`TrafficPipeline` `frame_stride=2` + end-to-end JPEG/counting, `PipelineWorker` background thread lifecycle + invalid video source `"error"` handling)
- `backend/tests/test_tracker_voting.py`: 2 tests (persistent ID + trajectory length capping + speed calculation, ByteTrack second-stage low-confidence retention + confidence-weighted class stabilization + `reset()`)
- `backend/tests/test_video_input.py`: 3 tests (`parse_video_source` variants, synthetic MP4 read/loop/source switching/cleanup, corrupt file `VideoSourceError`)

Result: **13 passed**.

---

## 4. Real Sample Video Verification and Benchmarks

Tested with `scripts/phase2_verify.py` on an **Apple M1 Pro (`arm64`)** running Python `3.11.18`, PyTorch `2.15.0`, Ultralytics `8.4.236`, and OpenCV `5.1.0.95` using active provider **`AppleMPS`** (`imgsz=640`, `conf=0.30`, `stride=1`, default wide trapezoid ROI and horizontal counting line at `y=0.62`):

| Video Clip | Resolution / FPS / Frames | Model Preset | Mean / P50 / P95 Latency (ms) | Effective Inference FPS | Unique Tracked IDs | Counted Crossings (`In` / `Out`) | Rolling Density Range & Conditions |
|------------|---------------------------|--------------|-------------------------------|-------------------------|--------------------|----------------------------------|------------------------------------|
| `sample_video.mp4` (elevated highway) | `1280x720`, `30.0 fps`, `601` | `yolov8n` | `13.43 / 13.17 / 16.24` | `74.46` | `55` | `27` (`16` / `11`: `25 car`, `2 truck`) | `2.90 - 25.27` (`Low / Smooth`: 601) |
| `sample_video.mp4` (elevated highway) | `1280x720`, `30.0 fps`, `601` | `yolov8s` | `16.96 / 16.78 / 18.21` | `58.97` | `83` | `30` (`16` / `14`: `25 car`, `1 bus`, `4 truck`) | `5.72 - 36.33` (`Low / Smooth`: 477, `Medium / Moderate`: 124) |
| `car-detection.mp4` (urban overhead) | `768x432`, `12.5 fps`, `377` | `yolov8n` | `10.12 / 9.30 / 12.88` | `98.80` | `7` | `2` (`1` / `1`: `1 car`, `1 bus`) | `0.00 - 10.66` (`Low / Smooth`: 377) |
| `person-bicycle-car-detection.mp4` (pedestrian + car) | `768x432`, `12.0 fps`, `647` | `yolov8n` | `9.86 / 9.18 / 12.83` | `101.43` | `2` | `2` (`0` / `2`: `2 car`) | `0.00 - 12.49` (`Low / Smooth`: 647) |

Visual inspection of saved annotated keyframes confirmed:
- On `sample_video_yolov8s_f0150.jpg`: bounding boxes, `#ID Category Conf` badges, trajectory trails, translucent ROI polygon, horizontal counting line with `IN`/`OUT` markers, and top-left HUD render cleanly without clipping. ByteTrack retained low-confidence distant car `#3` (`0.22`) alongside confident detections (`#5`, `#14`, `#16`, `#19`).
- On `person-bicycle-car-detection_yolov8n_f0060.jpg`: pedestrians in frame are completely excluded from vehicle detections, counts, and ROI occupancy.

---

## 5. Observed Limitations

1. **Background sign false positive in `yolov8s` on `sample_video.mp4`**: Under the default wide trapezoid ROI (`(0.06, 0.34)` to `(0.98, 0.94)`), `yolov8s` misclassifies a rectangular green highway sign on the right grass embankment as a stationary `truck` (`#4 Truck 0.63` in frame 150). Because it is stationary outside the road lanes, it never crosses the virtual counting line (leaving directional counts accurate), and tightening the ROI polygon to cover only active asphalt lanes via Phase 3/4 Settings excludes it from ROI occupancy.
2. **Long-track class shifts on distant vehicles**: Despite confidence-weighted majority voting, the sum of unique track IDs per category can exceed total unique IDs (`50 + 1 + 13 = 64` vs `55` unique IDs on `sample_video.mp4` with `yolov8n`) when a vehicle's cumulative confidence shifts between `car` and `truck` as it recedes toward the horizon.
3. **Uncalibrated density and condition indicator**: `TrafficAnalysisEngine` provides relative video-analytics estimates rather than calibrated physical traffic engineering measurements (speed in km/h or vehicles/km/lane).
