# Phase 3 Report: FastAPI Backend, SQLite Analytics, and Real-Time Streaming

## 1. Backend Architecture & Module Inventory

Phase 3 wraps the Phase 2 computer vision pipeline in a modular FastAPI + SQLAlchemy + SQLite backend while preserving a single shared CV inference thread independent of connected browser clients:

| Module | Responsibility | Key Symbols |
|--------|---------------|-------------|
| `backend/app/config.py` | Environment-driven settings (`TRAFFIC_*` prefix, `.env` support), directory setup, and default pipeline config | `AppSettings` |
| `backend/app/db/database.py` | SQLAlchemy 2.x SQLite engine (`WAL` journal mode, `foreign_keys=ON`, `check_same_thread=False`) and session factory | `Base`, `create_db_engine`, `create_session_factory`, `init_db` |
| `backend/app/db/models.py` | Normalized historical persistence schema (no raw video frames stored) | `MonitoringSession`, `TrafficSnapshot`, `CrossingEvent` |
| `backend/app/db/stats_manager.py` | Thread-safe periodic snapshot aggregator, duplicate-frame guard, multi-session summary query (avoiding cumulative double-counting), and CSV export | `StatisticsManager` |
| `backend/app/schemas.py` | Typed Pydantic v2 request/response schemas and `PipelineConfig` validation/conversion | `PipelineConfigSchema`, `CurrentSessionStatusSchema`, `AnalyticsSummarySchema`, `StartSessionRequest` |
| `backend/app/services/session_manager.py` | Coordinates the single `PipelineWorker`, live config updates, session reset/stop lifecycle, source discovery, and validated video uploads | `TrafficSessionManager` |
| `backend/app/api/routes_sessions.py` | Session control (`start`, `stop`, `reset`, `current`) and video source listing/uploading | `router` (`/api/sessions/*`, `/api/sources*`) |
| `backend/app/api/routes_config.py` | Live pipeline configuration read, partial/full update, and default reset | `router` (`/api/config*`) |
| `backend/app/api/routes_analytics.py` | Historical session listing/detail/delete, aggregated summary + timeline, raw snapshots, and CSV download | `router` (`/api/analytics/*`) |
| `backend/app/api/routes_stream.py` | Non-blocking MJPEG live video stream, latest JPEG snapshot endpoint, and WebSocket real-time telemetry | `router` (`/api/stream/*`, `/ws/live`) |
| `backend/app/main.py` | FastAPI application factory (`create_app`), lifespan DB init + graceful worker shutdown, CORS middleware, and `/api/health` | `create_app`, `app` |

Additional updates:
- `backend/app/cv/pipeline_worker.py`: Added optional backward-compatible `on_status_change` callback so natural video completion or worker errors flush and close the active SQLite `MonitoringSession`.
- `backend/.env.example`: Documented environment variable configuration template.
- `backend/requirements.txt`: Added `httpx>=0.27.0` for FastAPI `TestClient`.

---

## 2. API Reference

### Health & Sources
- `GET /api/health` : Service status, active worker state, active session ID, and database readiness.
- `GET /api/sources` : Lists available sample videos (`backend/data/samples`), uploaded videos (`backend/uploads`), and `webcam:0`.
- `POST /api/sources/upload` : Multipart video upload (`.mp4`, `.avi`, `.mov`, `.mkv`, `.webm`), enforces `TRAFFIC_MAX_UPLOAD_SIZE_MB`, probes decodability via `VideoInputManager`, and removes invalid/corrupt uploads automatically.

### Monitoring Sessions
- `GET /api/sessions/current` : Returns active `session_id`, `status`, `video_metadata`, latest `telemetry`, and active `config`.
- `POST /api/sessions/start` : Validates video source, stops any prior session cleanly, creates a new `MonitoringSession` row, and starts the single `PipelineWorker`.
- `POST /api/sessions/stop` : Stops `PipelineWorker`, flushes buffered statistics, and marks the DB session `"stopped"`.
- `POST /api/sessions/reset` : Closes the current session cleanly, opens a fresh `MonitoringSession` on the active stream, and resets tracker/counting/density state.

### Live Configuration
- `GET /api/config` : Current `PipelineConfig` (detection model/confidence/imgsz/stride, counting line, polygon ROI, density & classification thresholds).
- `PUT /api/config` : Validates and applies partial or full configuration updates live to the running worker.
- `POST /api/config/reset` : Restores default configuration values.

### Streaming & Real-Time Telemetry
- `GET /api/stream/video` : `multipart/x-mixed-replace; boundary=frame` MJPEG video stream capped at `TRAFFIC_STREAM_FPS` (default `15 FPS`), independent of YOLO inference FPS.
- `GET /api/stream/frame` : Latest annotated JPEG (`image/jpeg`, `Cache-Control: no-store`).
- `WS /ws/live` : Pushes immediate live status JSON on connect, then updates at `TRAFFIC_WS_BROADCAST_HZ` (default `3 Hz`), responding `{"type": "pong"}` to `"ping"`.

### Historical Analytics
- `GET /api/analytics/sessions` : Filterable by `start_date`, `end_date`, `limit`, `offset`.
- `GET /api/analytics/sessions/{session_id}` : Single session summary.
- `DELETE /api/analytics/sessions/{session_id}` : Deletes a completed/stopped session and cascades to snapshots and crossings (`409 Conflict` if active).
- `GET /api/analytics/summary` : Filterable by `session_id`, `start_date`, `end_date`. Returns session count, snapshot count, accurate cross-session vehicle counts (reading each session's latest cumulative snapshot rather than summing cumulative snapshots), category breakdown, avg/peak density, 3-tier condition distribution, and chronological timeline points.
- `GET /api/analytics/snapshots` : Paginated historical `TrafficSnapshot` rows.
- `GET /api/analytics/export/csv` : Downloads filtered historical snapshots as CSV (`Content-Disposition: attachment`).

---

## 3. SQLite Schema & Write Strategy

Three normalized tables in `backend/data/traffic_monitor.db` (WAL mode, foreign keys enabled):
1. `monitoring_sessions`: Session metadata, serialized `config_json`, lifecycle status, timestamps, and final summary totals.
2. `traffic_snapshots`: Periodic aggregated metrics flushed every `TRAFFIC_STATS_FLUSH_INTERVAL_SEC` seconds (default `5.0 s`) plus final flush on stop/completion. Enforces `UNIQUE (session_id, frame_index)` to prevent duplicate rows. Stores both cumulative counts and `interval_*` deltas per flush window.
3. `crossing_events`: Individual line-crossing events with `UNIQUE (session_id, line_id, track_id, direction)` matching `CountingEngine` deduplication.

---

## 4. Verification Results

### Automated Test Suite (`pytest`)
Executed `.venv/bin/pytest backend/tests -v` (Python `3.11.18`, `pytest 9.2.0`):
- Phase 2 CV suite (`test_video_input.py`, `test_tracker_voting.py`, `test_counter.py`, `test_analyzer.py`, `test_pipeline_integration.py`): **13 passed**
- Phase 3 DB & API suite (`test_stats_manager.py`, `test_api_routes.py`): **5 passed** (periodic flush throttling, duplicate-snapshot prevention, multi-session summary accuracy, CSV export, config validation `422`, upload validation `201`/`400`, MJPEG streaming, WebSocket `/ws/live`, reset/stop/delete lifecycle)
- **Total: 18 passed in 3.12s**.

### Real-Video FastAPI End-to-End Smoke Test
Tested `create_app()` with `TestClient` against `backend/data/samples/sample_video.mp4` (`yolov8n`, `stats_flush_interval_sec=1.0`, temporary SQLite DB):
- Active hardware provider: **`AppleMPS`** at **`66.73 FPS`** (`123` frames processed before stop)
- `/api/stream/frame`: valid `150,079`-byte JPEG returned
- `/api/stream/video?max_frames=2`: `2` valid `multipart/x-mixed-replace` JPEG chunks streamed
- `/ws/live`: received real live telemetry JSON
- SQLite persistence & analytics: `4` periodic snapshots written, `total_counted: 4` (`incoming: 2`, `outgoing: 2`, `car: 4`), `avg_density_score: 7.88`, `peak_density_score: 13.21`, and `4` rows exported via `/api/analytics/export/csv`.

---

## 5. Running the Backend Locally

From the project root:

```bash
./.venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```

Interactive OpenAPI docs are available at `http://127.0.0.1:8000/docs`.

---

## 6. Remaining Limitations

- **Single active camera/video pipeline**: By design for local laptop execution, one `PipelineWorker` processes one active video stream at a time (shared across all browser clients).
- **In-memory configuration persistence**: Live `PUT /api/config` changes apply immediately to the running worker and are recorded in each new `MonitoringSession.config_json`, while baseline defaults on server restart come from environment variables (`backend/.env`).
- **Webcam enumeration**: `GET /api/sources` exposes `webcam:0` by default rather than probing multiple OS camera indices on every request (to avoid macOS/Windows camera permission popups until the user starts webcam monitoring).
