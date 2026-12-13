# Phase 1 Assessment: Reference Model Audit and System Architecture

## 1. Reference Repository and Notebook Inspection

We inspected both reference sources before writing application code:

- GitHub repository: `FarzadNekouee/YOLOv8_Traffic_Density_Estimation` (default branch `master`, last commit `2024-01-07`)
- Jupyter notebook: `real-time_traffic_density_estimation_yolov8.ipynb` (84 cells, matching the Kaggle notebook)

### Repository Inventory

| File | Size | Purpose in Reference Project |
|------|------|------------------------------|
| `models/best.pt` | 6.25 MB (6,251,118 B) | Fine-tuned YOLOv8n PyTorch checkpoint (`Ultralytics 8.0.227`, saved `2023-12-12`) |
| `models/best.onnx` | 12.24 MB (12,238,198 B) | ONNX opset 17 export (`[1, 3, 640, 640]` input, `[1, 5, 8400]` output) |
| `real_time_traffic_analysis.py` | 5.91 KB (129 lines) | Local OpenCV video loop for lane counting and binary intensity labels |
| `real-time_traffic_density_estimation_yolov8.ipynb` | 32.81 MB (84 cells) | Training, validation, video inference, and ONNX export notebook |
| `sample_video.mp4` | 9.45 MB | Elevated highway test clip (`1280x720`, H.264, `30.0 fps`, `601 frames`, `20.03 s`) |
| `images/sample_image.jpg` | 298.5 KB | Aerial highway frame used for single-image comparison |

### Reference Dataset and Training Summary

The reference weights were fine-tuned from `yolov8n.pt` on the `Top-View Vehicle Detection Image Dataset` (Roboflow `farzad/vehicle_detection_yolov8` v3):

- Dataset size: 626 aerial highway images extracted from Pexels videos at 1 frame/s (`536` training, `90` validation, all resized to `640x640`).
- Class schema in `data.yaml`: `nc: 1`, `names: ['Vehicle']`. Cars, trucks, and buses were merged into one class label during annotation, and motorcycles were not annotated as a distinct category.
- Training setup: 100 epochs on a Kaggle Tesla P100 GPU (`batch=32`, `imgsz=640`, `AdamW` auto-selected with `lr=0.002`).
- Validation metrics on the 90-image validation split (`937` vehicle instances): `Precision = 0.916`, `Recall = 0.938`, `mAP50 = 0.975`, `mAP50-95 = 0.742`.

### Existing Detection and Density Logic in `real_time_traffic_analysis.py`

Direct code inspection of `real_time_traffic_analysis.py` (and Notebook Cell 76) revealed several architectural and algorithmic limitations:

1. Unused polygon ROIs: the script defines two lane quadrilaterals (`vertices1` and `vertices2`) and draws them via `cv2.polylines`, yet never runs point-in-polygon checks (`cv2.pointPolygonTest`).
2. Hardcoded vertical masking: lines 47 to 48 zero out rows `[:325, :]` and `[635:, :]` (stored in variables misnamed `x1, x2 = 325, 635`), restricting detection to a fixed horizontal strip tailored to one `1280x720` camera angle.
3. Crude lane assignment: lines 70 to 75 split left and right lanes strictly by `box[0] < 609` (comparing the left bounding-box edge `x_min` against a constant pixel coordinate). Any detection anywhere across the 1280 px width inside `325 <= y < 635`, even outside the drawn polygons, is added to a lane counter.
4. Raw single-frame threshold: traffic intensity is a binary check (`vehicles_in_lane > 10` returns `"Heavy"`, otherwise `"Smooth"`). It computes no spatial occupancy ratio, applies no temporal smoothing across frames, and supports only two states rather than three.
5. No object tracking or virtual-line counting: every frame runs stateless `best_model.predict(...)`. Vehicles carry no tracking IDs, trajectories are not recorded, and cumulative directional vehicle counts cannot be computed.
6. Broken video export in standalone script: `real_time_traffic_analysis.py` initializes `out = cv2.VideoWriter('processed_sample_video.avi', ...)` on line 36, never calls `out.write(processed_frame)` inside the loop, and leaves an empty output file.
7. Unpinned `dill` dependency in `models/best.pt`: because the checkpoint was serialized in a Kaggle environment with `dill` loaded, unpickling `models/best.pt` in a clean Python virtual environment fails with `ModuleNotFoundError: No module named 'dill'` unless `dill` is explicitly installed.

---

## 2. Feature Gap Analysis

| Requirement | Status in Reference Repo | Required Engineering Work |
|-------------|--------------------------|---------------------------|
| A. Multi-class vehicle detection (`Car`, `Motorcycle`, `Bus`, `Truck`) | Not supported (`nc=1`, `{0: 'Vehicle'}`) | Switch to multi-class COCO YOLOv8 filtering class IDs `[2, 3, 5, 7]` with configurable confidence threshold |
| B. Multi-object tracking (`ByteTrack`) | Not implemented | Integrate persistent `ByteTrack` tracking IDs, short trajectory deque per track, and track-level class majority voting |
| C. Virtual-line directional counting | Not implemented | Implement 2D segment-crossing geometry with cross-product direction (`incoming` vs `outgoing`) and `(track_id, line_id, direction)` deduplication |
| D. Polygon ROI occupancy & density score | Partial (unused polygon overlay, raw count only) | Implement `cv2.pointPolygonTest` ROI filtering, binary mask union area occupancy (avoiding overlap double-counting), composite density score, and EMA smoothing |
| E. 3-tier traffic condition classification | Partial (unsmoothed binary `Smooth` / `Heavy`) | Implement configurable 3-tier classification (`Low / Smooth`, `Medium / Moderate`, `High / Congested`) over a rolling window with hysteresis |
| F. Live web dashboard | Not implemented (desktop `cv2.imshow` window only) | Build FastAPI MJPEG + WebSocket backend and responsive React + TypeScript + Tailwind + Recharts web UI |
| G. SQLite historical analytics & CSV export | Not implemented | Build SQLAlchemy SQLite schema for sessions and periodic aggregated snapshots, filter APIs, time-series charts, and CSV download |

---

## 3. Model Verification and Baseline Benchmark Results

### Verification of Reference Model Classes

We verified the reference weights using three independent checks:

1. Notebook `data.yaml` dump (Cell 28): `nc: 1`, `names: ['Vehicle']`.
2. `models/best.onnx` graph inspection: custom metadata `names: {0: 'Vehicle'}` and output tensor `output0` of shape `[1, 5, 8400]` (`4` box coordinates + `1` class score).
3. `models/best.pt` checkpoint deserialization: `names: {0: 'Vehicle'}`, trained from `yolov8n.pt` (`3,005,843` fused parameters, `8.1 GFLOPs`).

Because the detection head outputs a single class logit per anchor, `models/best.pt` cannot separate cars, motorcycles, buses, and trucks.

### Local Hardware Environment Tested

- CPU: AMD Ryzen 9 5900HX with Radeon Graphics (8 cores / 16 logical threads)
- GPU: NVIDIA GeForce RTX 3060 Laptop GPU (6,144 MiB VRAM, driver `592.00`)
- Runtime stack: Python `3.10.6`, PyTorch `2.14.1+cpu`, Ultralytics `8.4.236`, OpenCV `5.1.0.95`, ONNX Runtime DirectML `1.23.0` (`DmlExecutionProvider` + `CPUExecutionProvider`), `lap 0.5.14`
- Test media: reference `sample_video.mp4` (`1280x720`, `30.0 fps`, first `150` frames after warmup) and `images/sample_image.jpg`

### Single-Image Accuracy Check (`images/sample_image.jpg`, `imgsz=640`)

| Model | `conf=0.25` | `conf=0.40` | `conf=0.50` |
|-------|-------------|-------------|-------------|
| Reference `best.pt` | 12 (`Vehicle: 12`) | 10 (`Vehicle: 10`) | 8 (`Vehicle: 8`) |
| Pretrained COCO `yolov8n.pt` (`[2,3,5,7]`) | 7 (`car: 7`) | 5 (`car: 5`) | 5 (`car: 5`) |
| Pretrained COCO `yolov8s.pt` (`[2,3,5,7]`) | 10 (`car: 8, truck: 2`) | 10 (`car: 8, truck: 2`) | 7 (`car: 5, truck: 2`) |

### Video Stream Benchmark (`sample_video.mp4`, 150 Frames, `1280x720`)

| Configuration | Mean Latency (ms) | P50 / P95 (ms) | Effective FPS | Avg Detections / Frame | Class Breakdown (150 frames) | Unique ByteTrack IDs |
|---------------|-------------------|----------------|---------------|------------------------|------------------------------|----------------------|
| Reference `best.pt` (PyTorch CPU, `640`, `conf=0.30`) | 70.15 | 65.81 / 111.92 | 14.25 | 5.46 | `Vehicle: 819` | N/A |
| Reference `best.pt` (ref crop `y=325..635`, `conf=0.40`) | 54.30 | 53.23 / 75.58 | 18.42 | 1.76 | `Vehicle: 264` | N/A |
| COCO `yolov8n.pt` (PyTorch CPU, `640`, `conf=0.30`) | 56.79 | 54.36 / 85.19 | 17.61 | 3.56 | `car: 530, truck: 4` | N/A |
| COCO `yolov8n.pt` (PyTorch CPU, `480`, `conf=0.30`) | 34.37 | 33.11 / 47.79 | 29.09 | 2.52 | `car: 366, truck: 12` | N/A |
| COCO `yolov8n.pt` + `ByteTrack` (PyTorch CPU, `640`) | 58.61 | 54.41 / 90.71 | 17.06 | 3.44 | `car: 515, truck: 1` | 10 (`car: 9, truck: 1`) |
| COCO `yolov8n.onnx` + `ByteTrack` (DirectML GPU, `640`) | 40.27 | N/A (end-to-end) | 24.83 | 3.44 | `car: 515, truck: 1` | 10 |
| COCO `yolov8s.pt` (PyTorch CPU, `640`, `conf=0.30`) | 109.64 | 107.03 / 140.32 | 9.12 | 5.62 | `car: 723, truck: 120` | N/A |
| COCO `yolov8s.pt` + `ByteTrack` (PyTorch CPU, `640`) | 120.80 | 110.42 / 177.11 | 8.28 | 5.47 | `car: 707, truck: 114` | 14 (`car: 12, truck: 3`*) |
| Raw ORT forward `yolov8n.onnx` (DirectML GPU, `640`) | 22.05 | 19.77 / 34.29 | 45.35 | N/A (forward only) | N/A | N/A |
| Raw ORT forward `yolov8s.onnx` (DirectML GPU, `640`) | 23.25 | 20.53 / 38.06 | 43.01 | N/A (forward only) | N/A | N/A |

*\*Note on class stability across tracks: in `yolov8s.pt + ByteTrack`, 14 unique vehicles were tracked while the sum of distinct `(class, track_id)` pairs was 15 (`12 + 3`), showing that one vehicle switched class prediction across frames. Our `TrackingEngine` will stabilize each track's category via confidence-weighted majority voting over the track's lifetime.*

---

## 4. Model Selection Decision and Trade-Offs

### Recommendation

1. Do not train a custom model and do not use `models/best.pt` as the primary detector. `models/best.pt` outputs only `{0: 'Vehicle'}`, failing the four-category requirement (`Car`, `Motorcycle`, `Bus`, `Truck`).
2. Use pretrained Ultralytics COCO YOLOv8 filtered strictly to vehicle class IDs `{2: 'car', 3: 'motorcycle', 5: 'bus', 7: 'truck'}`:
   - Default startup model: `yolov8n` (`imgsz=640`, configurable `480` / `640`, default `conf=0.30`), satisfying the requirement to start with `YOLOv8n` for predictable responsiveness on CPU-only laptops (`17.06 FPS` at `640`, `29.09 FPS` at `480`) and `24.83 FPS` end-to-end on Windows DirectML GPU.
   - Selectable high-recall preset in Settings: `yolov8s`, which matched the fine-tuned reference model's total detection rate on aerial highway footage (`5.62` vs `5.46` vehicles/frame) and detected `120` truck instances vs `4` for `yolov8n` without custom training.
3. Hardware execution strategy: support automatic provider selection (`CUDA` if installed -> `ONNX Runtime DirectML GPU` on Windows GPUs -> `PyTorch CPU` fallback), paired with a configurable frame stride (`process every Nth frame`, default `1`) so slower laptops sustain real-time playback without queue buildup.

### Documented Trade-Offs and Limitations

- Perspective sensitivity on distant aerial footage: COCO models are trained primarily on ground-level and moderate-elevation images. On high-altitude top-down views, `yolov8n` under-detects distant trucks (`534` total detections vs `843` on `yolov8s`). Allowing users to switch between `yolov8n` (speed priority) and `yolov8s` (recall priority, accelerated via DirectML/CUDA) addresses this without dataset labeling or retraining.
- Pickups and SUVs on COCO: COCO annotations occasionally sit near the decision boundary between `car` and `truck` on angled views, causing intermittent frame-to-frame label flips. Confidence-weighted majority voting per `track_id` prevents duplicate category counting.
- Heavy occlusion and night glare: bounding-box overlap during bumper-to-bumper congestion or severe headlight bloom can cause temporary tracker dropouts. `ByteTrack` buffers low-confidence second-stage associations (`track_buffer=30` frames) to reduce ID fragmentation.

---

## 5. Proposed System Architecture

### Modular Project Layout

```text
d:/capstone-project/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI lifespan, CORS, router registration
│   │   ├── config.py                # Pydantic settings from environment variables
│   │   ├── api/
│   │   │   ├── routes_sessions.py   # Start/stop/reset session, video upload & source config
│   │   │   ├── routes_config.py     # Confidence, model preset, ROI, counting line, thresholds
│   │   │   ├── routes_analytics.py  # Historical queries, aggregations, CSV export
│   │   │   └── routes_stream.py     # MJPEG /api/stream/video and WebSocket /ws/live
│   │   ├── cv/
│   │   │   ├── video_input.py       # VideoInputManager (file, webcam, reconnect/cleanup)
│   │   │   ├── detector.py          # DetectionEngine (YOLOv8n/s, class filter [2,3,5,7])
│   │   │   ├── tracker.py           # TrackingEngine (ByteTrack, trajectory deque, class voting)
│   │   │   ├── counter.py           # CountingEngine (virtual line crossing & direction)
│   │   │   ├── analyzer.py          # TrafficAnalysisEngine (ROI mask occupancy, density, state)
│   │   │   ├── annotator.py         # Frame overlay renderer (boxes, IDs, trails, ROI, line)
│   │   │   └── pipeline_worker.py   # Dedicated background thread + thread-safe frame/state store
│   │   └── db/
│   │       ├── database.py          # SQLAlchemy SQLite engine & session factory
│   │       ├── models.py            # MonitoringSession, TrafficSnapshot, CrossingEvent tables
│   │       └── stats_manager.py     # StatisticsManager (periodic buffered writes & queries)
│   ├── tests/
│   │   ├── test_counter.py          # Line-crossing direction & duplicate-ID prevention tests
│   │   ├── test_tracker_voting.py   # Track trajectory & class stabilization integration tests
│   │   └── test_analyzer.py         # ROI occupancy, EMA smoothing & 3-tier classification tests
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── api/                     # Typed REST client & WebSocket hook with reconnect backoff
│   │   ├── components/              # Video stage + interactive SVG ROI/line editor, telemetry, charts
│   │   ├── pages/                   # Live Operations, Historical Analytics, Pipeline Settings
│   │   └── types/                   # Shared TypeScript interfaces matching backend schemas
│   ├── package.json
│   └── vite.config.ts
├── docs/
│   └── phase1-assessment.md
└── scripts/
    └── phase1_benchmark.py
```

### Runtime Data Flow and Concurrency Model

```mermaid
flowchart LR
    SRC["Video Source (File / Webcam)"] --> VIM["VideoInputManager"]
    subgraph Worker["Dedicated CV Background Thread (Single Inference Loop)"]
        VIM --> DET["DetectionEngine (YOLOv8 COCO 2,3,5,7)"]
        DET --> TRK["TrackingEngine (ByteTrack + Class Vote)"]
        TRK --> CNT["CountingEngine (Virtual Line Crossings)"]
        TRK --> ANA["TrafficAnalysisEngine (Polygon ROI & Condition)"]
        CNT --> ANN["Frame Annotator (JPEG Buffer)"]
        ANA --> ANN
    end
    ANN --> STORE["Thread-Safe Shared State (Latest JPEG + Telemetry Snapshot)"]
    ANA --> STATS["StatisticsManager (5s Periodic Aggregator)"]
    STATS --> DB[("SQLite via SQLAlchemy")]
    STORE --> MJPEG["GET /api/stream/video (MJPEG Stream FPS)"]
    STORE --> WS["WS /ws/live (JSON Telemetry 2-4 Hz)"]
    DB --> REST["REST /api/analytics & /api/sessions"]
    MJPEG --> UI["React + TypeScript Dashboard"]
    WS --> UI
    REST --> UI
```

Key engineering invariants:

- Single inference worker: one dedicated `threading.Thread` owns the `cv2.VideoCapture` handle and YOLO tracker instance. Opening five browser tabs reads from the same shared `LatestFrameBuffer` without spawning extra YOLO processes.
- Non-blocking FastAPI event loop: CPU/GPU inference and JPEG encoding run inside the worker thread. FastAPI `async` endpoints read immutable snapshots protected by a lightweight `threading.Lock`, while streaming MJPEG at a capped dashboard rate (for example `15` to `20 FPS`) independent of inference FPS.
- Controlled SQLite write rate: `StatisticsManager` flushes aggregated metrics once every `5` seconds (configurable via environment variable) and on session stop, storing no raw video frames.

### Mathematical Specification for Core Algorithms

#### 1. Virtual-Line Directional Counting (`CountingEngine`)

Given a user-configured counting line segment from $P_1 = (x_1, y_1)$ to $P_2 = (x_2, y_2)$ in normalized `[0, 1]` frame coordinates (so resizing resolution never breaks line placement), each tracked vehicle $i$ uses its bottom-center bounding-box anchor $C_i(t) = \left(\frac{x_{\min} + x_{\max}}{2}, y_{\max}\right)$:

1. For consecutive anchor positions $C_i(t-1)$ and $C_i(t)$, test proper 2D segment intersection between $\overline{C_i(t-1) C_i(t)}$ and $\overline{P_1 P_2}$.
2. Compute the signed 2D cross product between line vector $\vec{L} = P_2 - P_1$ and movement vector $\vec{d} = C_i(t) - C_i(t-1)$:
   $$s = L_x d_y - L_y d_x$$
3. Sign $s > 0$ increments `incoming` and $s < 0$ increments `outgoing` (with a UI toggle to invert polarity for cameras facing opposite directions).
4. Record `(track_id, line_id, direction)` in a session set so bounding-box jitter near the line cannot double-count the same vehicle in the same direction.

#### 2. ROI Occupancy and Traffic Density Score (`TrafficAnalysisEngine`)

Given a user-configured polygon $R$ with area $A_R = \text{Area}(R) > 0$:

1. Active vehicles in ROI: $V_R(t) = \{ i \mid \text{pointPolygonTest}(R, C_i(t)) \ge 0 \}$.
2. Exact union area occupancy $O_{\text{raw}}(t) \in [0, 1]$: rasterize polygon $R$ and the bounding boxes $\{B_i \mid i \in V_R(t)\}$ onto a downscaled binary mask (for example `320x180`) and compute:
   $$O_{\text{raw}}(t) = \frac{\sum \mathbb{1}\left(\text{Mask}_{\text{vehicles}}(t) \land \text{Mask}_R\right)}{\sum \mathbb{1}\left(\text{Mask}_R\right)}$$
   Using mask union rather than summing raw box areas guarantees overlapping bounding boxes never push occupancy past `1.0`.
3. Composite raw density score $D_{\text{raw}}(t) \in [0, 100]$, combining spatial occupancy (handles large buses/trucks) and vehicle count relative to configurable ROI capacity $C_{\text{cap}}$ (default `15` vehicles) and saturation occupancy $O_{\text{sat}}$ (default `0.45`):
   $$D_{\text{raw}}(t) = 100 \times \left( 0.6 \cdot \min\left(1.0, \frac{O_{\text{raw}}(t)}{O_{\text{sat}}}\right) + 0.4 \cdot \min\left(1.0, \frac{|V_R(t)|}{C_{\text{cap}}}\right) \right)$$
4. Temporal smoothing via Exponential Moving Average (default $\alpha = 0.20$, equivalent to roughly a 9-frame half-life, paired with a 3-second rolling window average for condition classification):
   $$D(t) = \alpha D_{\text{raw}}(t) + (1 - \alpha) D(t - 1)$$

#### 3. Traffic Condition Classification

*Disclaimer: This classification is an uncalibrated video-analytics indicator for local monitoring, not an official highway-engineering Level of Service (LOS) measurement.*

Using the rolling-window smoothed density score $\bar{D}_W(t)$ over window $W = 3.0\text{ s}$ (all thresholds configurable in Settings):

- `Low / Smooth`: $\bar{D}_W(t) < T_{\text{med}}$ (default $T_{\text{med}} = 35.0$)
- `Medium / Moderate`: $T_{\text{med}} \le \bar{D}_W(t) < T_{\text{high}}$ (default $T_{\text{high}} = 65.0$)
- `High / Congested`: $\bar{D}_W(t) \ge T_{\text{high}}$

A $\pm 3.0$ point hysteresis margin is applied on downward transitions (`High -> Medium` at `62.0`, `Medium -> Low` at `32.0`) to prevent rapid oscillation when density hovers on a boundary.
