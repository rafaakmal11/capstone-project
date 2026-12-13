# Real-Time Traffic Monitoring System Using Computer Vision

A local, software-only web application for real-time traffic video analysis. It detects and tracks vehicles across four categories (`Car`, `Motorcycle`, `Bus`, `Truck`), counts directional crossings over a configurable virtual line, estimates traffic density inside a polygon Region of Interest (ROI), classifies traffic conditions into three smoothed tiers, and stores timestamped analytics in SQLite for historical charting and CSV export.

Designed to run locally on a standard laptop or desktop without embedded hardware, message brokers, or paid cloud services.

---

## Key Capabilities

- **Multi-class vehicle detection (YOLOv8 COCO)**: Filters strictly to COCO classes `{2: car, 3: motorcycle, 5: bus, 7: truck}` so pedestrians, bicycles, and unrelated objects are never counted as vehicles. Supports `yolov8n` (default speed preset) and `yolov8s` (high-recall preset) with configurable confidence threshold, input resolution (`320 / 480 / 640 / 960`), and frame stride.
- **Persistent multi-object tracking (ByteTrack)**: Maintains persistent tracking IDs across frames, uses two-stage low-confidence association (`0.12` floor) to survive brief partial occlusions, records bounded trajectory histories, estimates normalized vehicle speed, and applies confidence-weighted majority class voting per track ID to reduce label flicker.
- **Directional virtual-line counting**: Uses 2D parametric segment intersection and signed cross-product direction (`incoming` vs `outgoing`, invertible per camera angle) with `(track_id, line_id, direction)` deduplication so bounding-box jitter never double-counts a vehicle.
- **Polygon ROI occupancy and traffic density estimation**: Evaluates `cv2.pointPolygonTest` membership, rasterizes in-ROI vehicle boxes onto a cached `320x180` binary mask union (avoiding overlap double-counting), blends spatial occupancy and vehicle count with an optional low-speed congestion boost, and smooths output via EMA and a rolling time window.
- **Three-tier traffic condition classification**: Classifies smoothed density into `Low / Smooth`, `Medium / Moderate`, and `High / Congested` using configurable thresholds and downward hysteresis to prevent rapid boundary oscillation.
- **Live web dashboard and historical analytics**: React + TypeScript + Tailwind CSS + Recharts frontend consuming a single shared FastAPI CV worker via MJPEG (`/api/stream/video`), WebSocket (`/ws/live`), and REST (`/api/*`), complete with an interactive normalized SVG ROI/line editor, Dark/Light theme toggle, session/date filters, and CSV export.

---

## System Architecture

A single background worker thread (`PipelineWorker`) owns the OpenCV `VideoCapture` handle and YOLO/ByteTrack pipeline so multiple connected browser tabs share one inference loop without spawning extra detector processes or blocking FastAPI's async event loop.

```mermaid
flowchart LR
    SRC["Video Source (Sample / Upload / Webcam)"] --> VIM["VideoInputManager"]
    subgraph Worker["Single Dedicated CV Background Thread"]
        VIM --> DET["DetectionEngine (YOLOv8n/s COCO 2,3,5,7)"]
        DET --> TRK["TrackingEngine (ByteTrack + Class Vote)"]
        TRK --> ANA["TrafficAnalysisEngine (ROI Mask + EMA + Hysteresis)"]
        TRK --> CNT["CountingEngine (2D Line Intersection)"]
        ANA --> ANN["FrameAnnotator (JPEG Encoder)"]
        CNT --> ANN
    end
    ANN --> SNAP["Thread-Safe WorkerSnapshot (Latest JPEG + Telemetry)"]
    ANA --> STATS["StatisticsManager (Periodic SQLite Aggregator)"]
    STATS --> DB[("SQLite (WAL Mode)")]
    SNAP --> MJPEG["GET /api/stream/video (Capped MJPEG FPS)"]
    SNAP --> WS["WS /ws/live (Live Telemetry JSON)"]
    DB --> REST["REST /api/analytics & CSV Export"]
    MJPEG --> UI["React + Vite + TypeScript Dashboard"]
    WS --> UI
    REST --> UI
```

### Project Layout

```text
capstone-project/
├── backend/
│   ├── .env.example                 # Environment variable template (TRAFFIC_*)
│   ├── requirements.txt             # Python dependencies (Python 3.10+)
│   ├── app/
│   │   ├── main.py                  # FastAPI app factory, lifespan, CORS, /api/health
│   │   ├── config.py                # Pydantic BaseSettings from environment variables
│   │   ├── schemas.py               # Typed Pydantic v2 request/response schemas
│   │   ├── api/
│   │   │   ├── deps.py              # App state dependency accessors
│   │   │   ├── routes_sessions.py   # Start/stop/reset session, sources list, video upload
│   │   │   ├── routes_config.py     # Live pipeline configuration GET/PUT/reset
│   │   │   ├── routes_analytics.py  # Historical sessions, summary, snapshots, CSV export
│   │   │   └── routes_stream.py     # MJPEG /api/stream/video, /api/stream/frame, WS /ws/live
│   │   ├── cv/
│   │   │   ├── types.py             # Shared config & telemetry dataclasses
│   │   │   ├── video_input.py       # VideoInputManager (file/webcam, loop, cleanup)
│   │   │   ├── detector.py          # DetectionEngine (CUDA / AppleMPS / DirectML / CPU)
│   │   │   ├── tracker.py           # TrackingEngine (ByteTrack, trajectories, class voting)
│   │   │   ├── counter.py           # CountingEngine (virtual line crossing & deduplication)
│   │   │   ├── analyzer.py          # TrafficAnalysisEngine (ROI occupancy, density, condition)
│   │   │   ├── annotator.py         # FrameAnnotator (boxes, IDs, trails, ROI, line, HUD)
│   │   │   └── pipeline_worker.py   # TrafficPipeline & background PipelineWorker
│   │   ├── db/
│   │   │   ├── database.py          # SQLAlchemy SQLite engine (WAL mode, foreign_keys=ON)
│   │   │   ├── models.py            # MonitoringSession, TrafficSnapshot, CrossingEvent
│   │   │   └── stats_manager.py     # Periodic buffered writes, summary queries, CSV export
│   │   └── services/
│   │       └── session_manager.py   # TrafficSessionManager (single worker + uploads + DB)
│   └── tests/                       # 20 automated unit & integration tests (pytest)
├── frontend/
│   ├── src/
│   │   ├── api/                     # Typed REST client & WebSocket hook with reconnect backoff
│   │   ├── components/              # AppHeader, VideoStage, LiveTelemetryPanel, GeometryEditor
│   │   ├── pages/                   # LiveMonitorPage, AnalyticsPage, SettingsPage
│   │   └── types/                   # TypeScript contracts mirroring backend/app/schemas.py
│   ├── package.json
│   └── vite.config.ts               # Dev proxy (/api and /ws -> FastAPI backend)
├── scripts/
│   ├── phase1_benchmark.py          # Baseline reference vs COCO YOLOv8 benchmark
│   ├── phase2_verify.py             # CV pipeline video verification & keyframe generator
│   └── phase5_integration_test.py   # Real-video tracking, symmetry, classification & cleanup audit
└── docs/
    ├── phase1-assessment.md         # Reference repo audit, benchmarks, architecture spec
    ├── phase2-cv-pipeline.md        # CV modules, real video metrics, limitations
    ├── phase3-backend.md            # API reference, SQLite schema, smoke results
    ├── phase4-frontend.md           # Frontend components, contrast verification, build notes
    ├── phase5-integration-testing.md # Multi-video accuracy, concurrency & proxy test report
    └── screenshots/                 # Verified real annotated output frames
```

---

## Model Selection and Documented Limitations

### Reference Audit Summary

Inspection of the reference project (`FarzadNekouee/YOLOv8_Traffic_Density_Estimation`) confirmed that its fine-tuned `models/best.pt` and `models/best.onnx` checkpoints were trained with `nc: 1`, `names: {0: 'Vehicle'}` (output tensor `[1, 5, 8400]`). Because the detection head produces only one class logit per anchor, it cannot distinguish `Car`, `Motorcycle`, `Bus`, and `Truck`. In addition, the reference standalone script used stateless frame-by-frame prediction (no tracker or directional counting), hardcoded vertical pixel masking (`y = 325..635`), and an unsmoothed binary threshold (`> 10` vehicles).

### Selected Model Strategy

Rather than unnecessarily training a custom model, the system uses **pretrained Ultralytics COCO YOLOv8** filtered strictly to vehicle class IDs `{2: 'car', 3: 'motorcycle', 5: 'bus', 7: 'truck'}`:

- **Default startup preset (`yolov8n`)**: Fast on both laptop GPUs and CPU-only machines (`74.46 FPS` on Apple M1 Pro `AppleMPS`, `24.83 FPS` on Windows RTX 3060 DirectML, `17.06 FPS` on Ryzen 9 CPU at `imgsz=640`).
- **High-recall preset (`yolov8s`)**: Selectable live in Settings; matches the reference model's detection rate on elevated highway views while separating cars, buses, and trucks (`58.97 FPS` on Apple M1 Pro `AppleMPS`).
- **Automatic hardware execution priority**: `CUDA (cuda:0)` -> `AppleMPS (mps)` -> `ONNX Runtime DirectML (Windows)` -> `PyTorchCPU` -> `CPUExecutionProvider`, paired with configurable `frame_stride` for slower laptops.

### Known Limitations

1. **Perspective sensitivity on distant aerial views**: Pretrained COCO models see mostly ground-level and moderate-elevation traffic. On distant highway views, `yolov8n` can miss far-away trucks relative to `yolov8s`, and receding vehicles near the horizon can experience intermittent `car`/`truck` confidence shifts (reduced by 76.1% via per-track confidence-weighted majority voting).
2. **Background sign false positives under wide ROIs**: On `sample_video.mp4` with `yolov8s`, a rectangular green highway sign on the right grass embankment is occasionally detected as a stationary `truck` when the default wide trapezoid ROI covers the grass shoulder. Because it is stationary, it never crosses the virtual counting line, and tightening the ROI polygon to active asphalt lanes in Settings excludes it from ROI occupancy.
3. **Occlusion and nighttime glare**: Heavy bumper-to-bumper overlap or headlight bloom can cause temporary tracker drops; ByteTrack's second-stage low-confidence association (`track_buffer=30`) mitigates ID fragmentation but cannot eliminate all identity switches under prolonged full occlusion.
4. **Uncalibrated traffic indicator**: Density scores and condition labels are relative video-analytics indicators for local monitoring, not official highway-engineering Level of Service (LOS) measurements.

---

## Core Formulas and Classification Thresholds

### 1. Virtual-Line Directional Counting (`CountingEngine`)

Counting line endpoints $P_1 = (x_1, y_1)$ and $P_2 = (x_2, y_2)$ are stored in normalized `[0.0, 1.0]` coordinates and scaled to frame dimensions. Each tracked vehicle $i$ uses its bottom-center anchor $C_i(t) = \left(\frac{x_{\min} + x_{\max}}{2}, y_{\max}\right)$:

1. Compute line vector $\vec{L} = P_2 - P_1$ and displacement $\vec{d} = C_i(t) - C_i(t-1)$ (rejecting abnormal cross-screen jumps exceeding `0.45` of the frame diagonal).
2. Test parametric 2D segment intersection $P_1 + t\vec{L} = C_i(t-1) + u\vec{d}$ for $t \in [0, 1]$ and $u \in (0, 1)$. If $u \approx 1$ (anchor lands directly on the line), defer anchor update until the next frame resolves direction.
3. Determine direction from the signed 2D cross product $s = L_x d_y - L_y d_x$:
   - $s > 0 \rightarrow$ `incoming` (flipped when `invert_direction = true`)
   - $s < 0 \rightarrow$ `outgoing`
4. Record `(track_id, line_id, direction)` in a session deduplication set (and unique SQLite constraint) so each vehicle is counted at most once per line and direction.

### 2. ROI Occupancy and Traffic Density Score (`TrafficAnalysisEngine`)

Given a configurable polygon ROI $R$ (default capacity $C_{\text{cap}} = 15$ vehicles, saturation occupancy $O_{\text{sat}} = 0.45$):

1. **ROI membership**: $V_R(t) = \{ i \mid \text{pointPolygonTest}(R, C_i(t)) \ge 0 \}$.
2. **Binary mask union occupancy** $O_{\text{raw}}(t) \in [0, 1]$: rasterize $R$ and all in-ROI vehicle bounding boxes onto a cached `320x180` binary mask:
   $$O_{\text{raw}}(t) = \frac{\sum \mathbb{1}\left(\text{Mask}_{\text{vehicles}}(t) \land \text{Mask}_R\right)}{\sum \mathbb{1}\left(\text{Mask}_R\right)}$$
   Taking the binary mask union guarantees overlapping boxes never double-count area or exceed `1.0`.
3. **Composite raw density score** $D_{\text{raw}}(t) \in [0, 100]$ (default weights $w_{\text{occ}} = 0.60$, $w_{\text{cnt}} = 0.40$):
   $$D_{\text{base}}(t) = 100 \times \left( w_{\text{occ}} \cdot \min\left(1.0, \frac{O_{\text{raw}}(t)}{O_{\text{sat}}}\right) + w_{\text{cnt}} \cdot \min\left(1.0, \frac{|V_R(t)|}{C_{\text{cap}}}\right) \right)$$
   When `enable_speed_congestion_boost = true`, $|V_R(t)| \ge 4$, and mean normalized ROI speed $\bar{v}_R(t) < 0.035\text{ frame-units/s}$, an additive congestion boost up to $+12.0$ points is applied (capped at `100.0`):
   $$D_{\text{raw}}(t) = \min\left(100.0,\; D_{\text{base}}(t) + 12.0 \cdot \left(1 - \frac{\bar{v}_R(t)}{0.035}\right)\right)$$
4. **Temporal smoothing**:
   - Exponential Moving Average (default $\alpha = 0.20$): $D_{\text{ema}}(t) = \alpha D_{\text{raw}}(t) + (1 - \alpha) D_{\text{ema}}(t-1)$.
   - Rolling time-window mean $\bar{D}_W(t)$ over the last $W = 3.0\text{ s}$.

### 3. Traffic Condition Classification Thresholds

Using $\bar{D}_W(t)$ with configurable thresholds (default $T_{\text{med}} = 35.0$, $T_{\text{high}} = 65.0$, downward hysteresis margin $h = 3.0$):

| Traffic Condition | Upward Entry Rule | Downward Exit Rule |
|-------------------|-------------------|--------------------|
| `Low / Smooth` | Default initial state | Remains `Low / Smooth` until $\bar{D}_W(t) \ge 35.0$ |
| `Medium / Moderate` | $\bar{D}_W(t) \ge 35.0$ | Drops to `Low / Smooth` only when $\bar{D}_W(t) < 32.0$ ($T_{\text{med}} - h$) |
| `High / Congested` | $\bar{D}_W(t) \ge 65.0$ | Drops to `Medium / Moderate` when $\bar{D}_W(t) < 62.0$ ($T_{\text{high}} - h$), or directly to `Low / Smooth` below $32.0$ |

*Disclaimer: This classification is an uncalibrated video-analytics estimate for local dashboard visualization, not an official transportation engineering measurement.*

---

## Installation and Local Execution

### Prerequisites

- **Python 3.10 or 3.11** (tested with Python `3.11.18` on macOS Apple Silicon and Python `3.10.6` on Windows)
- **Node.js 20+** and **npm** (tested with Node `24.14.0` / npm `11.9.0`)

### 1. Backend Setup

From the project root:

```bash
# macOS / Linux (using Python 3.11)
python3.11 -m venv .venv
./.venv/bin/pip install --upgrade pip
./.venv/bin/pip install -r backend/requirements.txt

# Optional: copy environment configuration template
cp backend/.env.example backend/.env
```

On Windows PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\pip install --upgrade pip
.\.venv\Scripts\pip install -r backend\requirements.txt
copy backend\.env.example backend\.env
```

*(Note: Official `yolov8n.pt` / `yolov8s.pt` weights download automatically into `backend/models/` on first run when `TRAFFIC_AUTO_DOWNLOAD_WEIGHTS=true`.)*

### 2. Download Sample Traffic Video (Optional)

You can upload any `.mp4`, `.mov`, `.avi`, `.mkv`, or `.webm` clip through the Settings UI, use a local webcam (`webcam:0`), or download the reference highway test clip into `backend/data/samples/`:

```bash
mkdir -p backend/data/samples
curl -fL -o backend/data/samples/sample_video.mp4 \
  https://raw.githubusercontent.com/FarzadNekouee/YOLOv8_Traffic_Density_Estimation/master/sample_video.mp4
```

### 3. Frontend Setup

```bash
cd frontend
npm install
```

### 4. Start the Application

Run the backend and frontend in two separate terminals from the project root:

**Terminal 1 (FastAPI Backend on port 8000):**
```bash
./.venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```

**Terminal 2 (Vite Frontend on port 5173):**
```bash
cd frontend && npm run dev
```

Open **http://127.0.0.1:5173/** in your browser. Interactive FastAPI OpenAPI documentation is available at **http://127.0.0.1:8000/docs**.

### Environment Variables (`backend/.env`)

| Variable | Default | Purpose |
|----------|---------|---------|
| `TRAFFIC_DATABASE_URL` | `sqlite:///.../backend/data/traffic_monitor.db` | SQLite database path |
| `TRAFFIC_DEFAULT_MODEL_PRESET` | `yolov8n` | Initial detector preset (`yolov8n` or `yolov8s`) |
| `TRAFFIC_DEFAULT_CONF_THRESHOLD` | `0.30` | Initial YOLO confidence threshold (`0.05..0.95`) |
| `TRAFFIC_DEFAULT_IMGSZ` | `640` | Initial inference resolution (`320 / 480 / 640 / 960`) |
| `TRAFFIC_DEFAULT_FRAME_STRIDE` | `1` | Process every Nth frame (`1..10`) |
| `TRAFFIC_STATS_FLUSH_INTERVAL_SEC` | `5.0` | Periodic SQLite write interval in seconds |
| `TRAFFIC_STREAM_FPS` | `15.0` | Capped MJPEG streaming FPS (independent of inference FPS) |
| `TRAFFIC_WS_BROADCAST_HZ` | `3.0` | Live WebSocket telemetry update rate |
| `TRAFFIC_JPEG_QUALITY` | `80` | Annotated MJPEG compression quality (`30..95`) |
| `TRAFFIC_MAX_UPLOAD_SIZE_MB` | `250` | Maximum uploaded video size in MB |

---

## Backend API Summary

| Method & Endpoint | Purpose |
|-------------------|---------|
| `GET /api/health` | Service health, worker status, active session ID, DB check |
| `GET /api/sources` | List sample videos, uploaded videos, and `webcam:0` |
| `POST /api/sources/upload` | Upload and OpenCV-probe a local video file |
| `POST /api/sources/cctv/probe` | Open a CCTV stream URL and report resolution and FPS without saving it |
| `POST /api/sources/cctv`, `DELETE /api/sources/cctv/{id}` | Save or remove a CCTV camera in SQLite (credentials masked in every response) |
| `GET /api/sources/pantausemar` | Browse the public PANTAUSEMAR Kota Semarang camera catalog (`category`, `page`, `q`) |
| `GET /api/sessions/current` | Current session status, metadata, live telemetry, and config |
| `POST /api/sessions/start` | Validate source, create SQLite session, start shared worker |
| `POST /api/sessions/stop` | Stop worker, flush final statistics, close DB session |
| `POST /api/sessions/reset` | Close current session, open fresh session, reset counters |
| `GET / PUT /api/config`, `POST /api/config/reset` | Read, live-update, or reset pipeline config |
| `GET /api/stream/video`, `GET /api/stream/frame` | Non-blocking MJPEG stream and latest annotated JPEG frame |
| `WS /ws/live` | Real-time JSON telemetry stream (responds `pong` to `ping`) |
| `GET /api/analytics/sessions`, `DELETE /api/analytics/sessions/{id}` | Filterable historical session list and safe deletion |
| `GET /api/analytics/summary`, `GET /api/analytics/snapshots` | Aggregated counts, density trends, condition shares, timeline |
| `GET /api/analytics/export/csv` | Download filtered historical snapshots as CSV |

---

## Connecting a CCTV Camera

Open **Live Monitor** or **Settings** and click **Connect CCTV**. Two options:

1. **PANTAUSEMAR Kota Semarang**: pick a public city camera (for example Kyai Saleh, Bangkong, Kalibanteng) from `pantausemar.semarangkota.go.id`. These are public HLS `.m3u8` feeds, so no login is needed.
2. **Custom CCTV URL**: paste an `rtsp://`, `rtsps://`, `http://` (MJPEG), or `https://...m3u8` address. Use **Test Connection** to see the resolution and FPS before starting. A password in the URL is never returned by the API, stored in session history, or shown in error messages.

Notes and limits:

- Pasting the PANTAUSEMAR web page URL does not work. Choose a camera from the built-in browser instead.
- Network streams do not loop. A dropped stream is retried up to 3 times (0.5s, 1s, 2s) before the session ends with an error.
- Low-resolution feeds (for example 352x288) are upscaled to 960 px wide before overlays are drawn, so labels stay readable. Detection still runs on the original frame.
- Only cameras you are allowed to view should be connected. RTSP cameras must be reachable from the machine running the backend.
- Saved cameras keep the full URL (including password) in the local SQLite file `cctv_sources` table, so protect that file like any credential store.

---

## Testing Results and Benchmarks

### Automated Tests and Build

- **Backend unit & integration tests** (`./.venv/bin/pytest backend/tests -v`): **20/20 passed in 2.18s** (covering video input/cleanup, ByteTrack persistence & majority voting, line-crossing geometry & deduplication, ROI union occupancy & hysteresis, SQLite periodic flush & CSV export, REST/MJPEG/WebSocket endpoints, multi-client shared worker concurrency, live config updates, and date-range validation).
- **Frontend build** (`cd frontend && npm run build`): TypeScript (`tsc -b`) and Vite production build succeeded in `1.16s` with zero errors (`index-*.js`: `254.67 kB` / `77.90 kB` gzip; lazy `SettingsPage`: `18.61 kB`; lazy `AnalyticsPage`: `422.13 kB`).

### Real-Video Performance Benchmarks

Measured on **Apple M1 Pro (`arm64`, `AppleMPS`, Python `3.11.18`, PyTorch `2.15.0`, Ultralytics `8.4.236`, `imgsz=640`, `conf=0.30`)** via `scripts/phase2_verify.py`:

| Video Clip | Resolution / Frames | Model Preset | Mean / P50 / P95 Latency (ms) | Effective Inference FPS | Unique Tracks | Counted Crossings (`In` / `Out`) |
|------------|---------------------|--------------|-------------------------------|-------------------------|---------------|----------------------------------|
| `sample_video.mp4` | `1280x720`, `601` | `yolov8n` | `13.43 / 13.17 / 16.24` | `74.46` | `55` | `27` (`16` / `11`: `25 car, 2 truck`) |
| `sample_video.mp4` | `1280x720`, `601` | `yolov8s` | `16.96 / 16.78 / 18.21` | `58.97` | `83` | `30` (`16` / `14`: `25 car, 1 bus, 4 truck`) |
| `car-detection.mp4` | `768x432`, `377` | `yolov8n` | `10.12 / 9.30 / 12.88` | `98.80` | `7` | `2` (`1` / `1`: `1 car, 1 bus`) |
| `person-bicycle-car-detection.mp4` | `768x432`, `647` | `yolov8n` | `9.86 / 9.18 / 12.83` | `101.43` | `2` | `2` (`0` / `2`: `2 car`, pedestrians excluded) |

Cross-platform Phase 1 baseline on **Windows (`AMD Ryzen 9 5900HX` + `RTX 3060 Laptop GPU`, `sample_video.mp4`, `640`)**: `yolov8n + ByteTrack` achieved `17.06 FPS` on PyTorch CPU (`29.09 FPS` at `imgsz=480`) and `24.83 FPS` end-to-end on ONNX Runtime DirectML GPU.

### Phase 5 Real-Video Integration & Resource Audit (`scripts/phase5_integration_test.py`)

- **Counting directional symmetry**: Normal polarity (`16 in / 11 out`) matched inverted polarity (`11 in / 16 out`) identically with `0` duplicate-ID frames.
- **Tracking consistency**: `47.98`-frame mean track lifespan (`39`-frame median); confidence-weighted class voting cut frame-to-frame category flips from `71` raw flips to `17` (**76.1% reduction**).
- **Three-tier hysteresis stability**: Under thresholds `20 / 40` (`hysteresis=3.0`) on `sample_video.mp4`, all three states activated (`23` Low, `400` Medium, `178` High) with only `3` total state transitions across 601 frames.
- **Resource cleanup**: Across 3 consecutive real video sessions (including upload + invalid `404` recovery), RSS memory moved from `664.3 MB` to `666.7 MB` (`+2.4 MB`) with `0` leaked `traffic-cv-worker` threads.
- **Full-stack live proxy check (Vite -> FastAPI)**: Verified proxied REST, MJPEG (`multipart/x-mixed-replace`), WebSocket `/ws/live` (`62.88 FPS` live telemetry + `ping`/`pong`), SQLite persistence, and CSV export.

---

## Verified Visual Outputs

### Multi-Class Highway Detection, Tracking Trails, Virtual Line, and ROI (`yolov8n`, Frame 300)
![Highway traffic monitoring with yolov8n showing Car and Truck boxes, ByteTrack trails, IN/OUT line, ROI boundary, and 74.2 FPS HUD](docs/screenshots/highway-yolov8n-frame300.jpg)

### High-Recall Highway Comparison (`yolov8s`, Frame 150)
![Highway traffic monitoring with yolov8s showing retained low-confidence distant vehicles and roadside sign false positive outside active lanes](docs/screenshots/highway-yolov8s-frame150.jpg)

### Non-Vehicle Exclusion Verification (`yolov8n`, Frame 60)
![Pedestrian walking inside ROI with zero vehicle detections and zero occupancy confirming non-vehicle COCO classes are excluded](docs/screenshots/non-vehicle-exclusion-frame60.jpg)

---

## Detailed Phase Reports

- [Phase 1: Reference Model Assessment & Architecture](docs/phase1-assessment.md)
- [Phase 2: Computer Vision Pipeline & Benchmarks](docs/phase2-cv-pipeline.md)
- [Phase 3: FastAPI Backend, SQLite Schema & Streaming](docs/phase3-backend.md)
- [Phase 4: Frontend Dashboard & Accessibility Verification](docs/phase4-frontend.md)
- [Phase 5: Integration, Accuracy & Resource Testing](docs/phase5-integration-testing.md)
