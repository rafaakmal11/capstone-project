# Phase 5 Report: Full-Stack Integration, Verification, and Performance Audit

## 1. Integration Issues Identified & Fixed

1. **Date-range validation across Analytics APIs (`backend/app/api/routes_analytics.py`)**:
   - Added `_validate_date_range(start_date, end_date)` across `/api/analytics/sessions`, `/api/analytics/summary`, `/api/analytics/snapshots`, and `/api/analytics/export/csv` so inverted ranges (`start_date > end_date`) return explicit `400 Bad Request` instead of silently returning empty records.
   - Updated date filter labels in `frontend/src/pages/AnalyticsPage.tsx` to `Start Date (UTC)` and `End Date (UTC)` so users in non-UTC timezones see explicit UTC filtering behavior.
2. **MJPEG preview auto-recovery across session switches (`frontend/src/components/VideoStage.tsx`)**:
   - Added `useEffect` hooks resetting `streamBroken` and `previewPaused` whenever `session_id` changes or `status` enters `"starting"`, preventing a stale error state from persisting when switching video sources or resetting counts.
3. **Frontend route code-splitting (`frontend/src/App.tsx`)**:
   - Lazy-loaded `AnalyticsPage` (which pulls Recharts) and `SettingsPage` using `React.lazy` + `<Suspense>` with an accessible `StateBanner` fallback.
   - Reduced the initial Live Monitor JS bundle from `695.36 kB` (`196.47 kB` gzipped) to **`254.67 kB`** (**`77.90 kB`** gzipped) and eliminated Vite's 500 kB chunk-size warning.

---

## 2. Automated Test Suite Results (`pytest`)

Added `backend/tests/test_phase5_integration.py` covering concurrent multi-client reads against the single shared worker, live `PUT /api/config` updates while streaming, multi-source switching, natural video completion (`loop_file=False`), worker thread cleanup, and date-range `400` validation.

Executed `.venv/bin/pytest backend/tests -v`:
- **20 passed in 2.18s** (`test_analyzer.py`, `test_counter.py`, `test_tracker_voting.py`, `test_video_input.py`, `test_pipeline_integration.py`, `test_stats_manager.py`, `test_api_routes.py`, `test_phase5_integration.py`).

---

## 3. Real-Video Integration & Accuracy Verification (`scripts/phase5_integration_test.py`)

Executed on Apple M1 Pro (`arm64`, Python `3.11.18`, `AppleMPS` active):

### A. Counting Accuracy & Directional Symmetry (`sample_video.mp4`, `601 frames`, `yolov8n`)
- Normal line polarity: `total_counted = 27`, `incoming = 16`, `outgoing = 11` (`car: 25, motorcycle: 0, bus: 0, truck: 2`).
- Inverted line polarity (`invert_direction=True`): `total_counted = 27`, `incoming = 11`, `outgoing = 16`.
- Verified invariants:
  - `incoming_normal == outgoing_inverted` (`16 == 16`) and `outgoing_normal == incoming_inverted` (`11 == 11`).
  - `total_counted == incoming + outgoing == sum(by_category)`.
  - Zero duplicate track IDs within any frame (`duplicate_id_frames = 0`).

### B. Tracking Consistency & Class Stabilization (`sample_video.mp4`, `601 frames`, `yolov8n`)
- Unique tracked IDs: `55`
- Mean track lifespan: **`47.98 frames`** (`~1.60 s` at 30 FPS); median lifespan: **`39 frames`**
- Raw single-frame YOLO category flips across tracks: `71`
- Stabilized category flips after confidence-weighted majority voting: **`17`** (**76.1% reduction in class flicker**)

### C. Three-Tier Traffic Classification & Hysteresis (`sample_video.mp4`, `601 frames`, `yolov8s`)
- Configured with `capacity_vehicles=10`, `saturation_occupancy=0.35`, `medium_threshold=20.0`, `high_threshold=40.0`, `hysteresis=3.0` to exercise all three condition tiers on the 20-second clip:
  - `Low / Smooth`: `23` frames
  - `Medium / Moderate`: `400` frames
  - `High / Congested`: `178` frames
  - Rolling density range: `8.50` to `49.89`
  - **Total state transitions across 601 frames: `3`** (confirming smooth temporal hysteresis without boundary oscillation).

### D. Multi-Source Switching, Upload & Resource Cleanup
- Tested 3 consecutive real video sessions through FastAPI + SQLite (`sample_video.mp4`, multipart-uploaded `car-detection.mp4`, and `person-bicycle-car-detection.mp4`) plus invalid source `404` recovery:
  - Persisted database integrity: `3` sessions, `10` periodic snapshots, `2` crossing events.
  - Process RSS memory: `664.3 MB` before -> `666.7 MB` after (`+2.4 MB` across 3 consecutive YOLO sessions).
  - Active threads: `1` before -> `1` after; **leaked `traffic-cv-worker` threads: `0`**.

---

## 4. Full-Stack Live Proxy Verification (Vite -> FastAPI)

Started real `uvicorn` on `127.0.0.1:18000` and real Vite dev server on `127.0.0.1:15173` (`VITE_API_TARGET=http://127.0.0.1:18000`):
- Vite HTML serving (`GET /`): `200 OK`
- Proxied REST (`/api/health`, `/api/sources`, `/api/sessions/start`, `/api/sessions/current`, `/api/sessions/stop`, `/api/analytics/summary`, `/api/analytics/export/csv`): all `200 OK`
- Proxied MJPEG (`/api/stream/video?max_frames=2`) & snapshot (`/api/stream/frame`): valid JPEG (`143,844` bytes) and `2` multipart JPEG chunks streamed cleanly
- Proxied WebSocket (`ws://127.0.0.1:15173/ws/live`): connected cleanly, received live `AppleMPS` telemetry (`62.88 FPS`), and replied `{"type": "pong"}` to `"ping"`
- Persisted `3` periodic SQLite snapshots and exported `4` CSV lines (header + 3 rows), then terminated both processes cleanly.

---

## 5. Production Build Verification

Executed `cd frontend && npm run build`:
- `tsc -b && vite build` passed in `1.16s` with zero errors and zero chunk warnings:
  - `dist/assets/index-*.js`: `254.67 kB` (`77.90 kB` gzip)
  - `dist/assets/SettingsPage-*.js`: `18.61 kB` (`5.17 kB` gzip)
  - `dist/assets/AnalyticsPage-*.js`: `422.13 kB` (`114.72 kB` gzip)
  - `dist/assets/index-*.css`: `16.56 kB` (`4.61 kB` gzip)

---

## 6. Remaining Limitations

- **Physical webcam test**: Automated tests verify `webcam:0` parsing and source listing, while actual live USB/integrated camera capture depends on granting macOS/Windows OS camera permissions interactively in the user's terminal session.
- **Interactive Chrome DevTools visual click-through**: Because Chrome remote debugging (`DevToolsActivePort`) is not enabled on this host, live full-stack verification tested the real Vite + FastAPI HTTP/MJPEG/WebSocket stack programmatically rather than driving a visible Chrome window.
