# Phase 4 Report: Frontend Dashboard (React + Vite + TypeScript + Tailwind CSS + Recharts)

## 1. Frontend Architecture & File Inventory

Phase 4 delivers the responsive web operations console under `frontend/`, connected directly to the Phase 3 FastAPI REST, MJPEG, and WebSocket endpoints (proxied seamlessly through Vite dev server in local development):

| File | Responsibility |
|------|---------------|
| `frontend/package.json`, `tsconfig.json`, `vite.config.ts`, `index.html` | Vite 6 + React 19 + TypeScript 5.8 + Tailwind CSS v4 + Recharts 2 setup, `/api` and `/ws` dev proxy to `127.0.0.1:8000` |
| `frontend/src/index.css` | CSS custom property tokens for Control Room (Dark) and Daylight (Light) themes, base pointer-cursor affordance layer, `:focus-visible` outlines, and `prefers-reduced-motion` support |
| `frontend/src/types/traffic.ts` | Strict TypeScript contracts mirroring `backend/app/schemas.py` |
| `frontend/src/api/client.ts` | Typed REST client (`ApiError`), MJPEG stream URL builder, latest frame URL builder, WebSocket URL builder, and CSV export download URL builder |
| `frontend/src/api/useLiveTelemetry.ts` | `/ws/live` WebSocket client with initial REST hydration, bounded exponential reconnect backoff (`1s..8s`), and manual reconnect trigger |
| `frontend/src/components/Icons.tsx` | Custom minimal technical SVG icons (`aria-hidden="true"`, square stroke caps) |
| `frontend/src/components/AppHeader.tsx` | Responsive navigation shell: compact top bar on desktop/tablet, fixed safe-area bottom nav bar on mobile (`< 640px`), real backend/worker status indicator, and working Light/Dark theme toggle |
| `frontend/src/components/StateBanner.tsx` | Accessible `loading`, `empty`, `warning`, and `error` state banners naming cause and next action |
| `frontend/src/components/VideoStage.tsx` | 16:9 MJPEG live video preview (`fetchPriority="high"`, explicit width/height) with Pause/Resume Preview toggle, stream reload recovery, and idle/starting/error/disconnected states |
| `frontend/src/components/LiveTelemetryPanel.tsx` | Live traffic condition block with threshold tick meter, ROI occupancy, directional incoming/outgoing flow bar, category count table (`Car`, `Motorcycle`, `Bus`, `Truck`), and runtime inference FPS/latency/provider readout |
| `frontend/src/components/GeometryEditor.tsx` | Interactive normalized `[0.00, 1.00]` SVG editor over the latest video frame for dragging counting line endpoints (`P1`, `P2`) and ROI polygon vertices (`R1..Rn`), paired with full keyboard/numeric inputs (WCAG 2.5.7) |
| `frontend/src/pages/LiveMonitorPage.tsx` | Primary monitoring workspace combining source picker, loop toggle, Start/Stop/Reset controls, `VideoStage`, and `LiveTelemetryPanel` |
| `frontend/src/pages/AnalyticsPage.tsx` | Historical analytics workspace with session/date filters, working CSV export link, 4 Recharts visualizations (crossings timeline, density trend with threshold lines, condition share breakdown, vehicle category comparison), and recorded sessions table with filter and delete actions |
| `frontend/src/pages/SettingsPage.tsx` | Video source selection & real multipart upload form, `GeometryEditor`, YOLOv8 model/confidence/resolution/stride settings, and density/classification threshold form (`Save & Apply` / `Reset Defaults`) |
| `frontend/src/App.tsx`, `frontend/src/main.tsx` | View routing (`Live Monitor`, `Analytics`, `Settings`), skip-to-content link, and persisted Light/Dark theme management |

---

## 2. Design Decisions & Verified Accessibility

- **Design Read**: Real-time traffic operations and video-analytics console in a municipal traffic-management-center visual language (charcoal-slate dark default with highway-signal amber accent, plus a working daylight light theme toggle), set to dials **ENERGY 1 / RHYTHM 2 / MOTION 1**.
- **Contrast Verification (WCAG AA via `.agents/skills/antislop-human/contrast-check.py`)**:
  - Dark theme: primary text `#F1F5F8` on `#151A1F` (`15.97:1`), secondary text `#A7B4C0` on `#151A1F` (`8.28:1`), primary button `#11161B` on `#E89B1A` (`7.91:1`), smooth `#4ADE80` (`10.05:1`), moderate `#F5B041` (`9.31:1`), congested `#F87171` (`6.33:1`), control borders `#647485` (`3.65:1` >= `3.0:1`).
  - Light theme: primary text `#14191E` on `#FFFFFF` (`17.68:1`), secondary text `#4A5662` on `#FFFFFF` (`7.50:1`), primary button `#FFFFFF` on `#9A5B00` (`5.43:1`), semantic status pills (`6.23:1` to `6.58:1`), control borders `#7A8794` (`3.67:1` >= `3.0:1`).
- **Responsive Reflow**:
  - Desktop (`>= 1024px`): Asymmetric 2-column live workspace (`1.65fr` video stage + `1fr` telemetry rail), 2-column chart grids, compact top bar.
  - Tablet (`640px - 1023px`): Video stage stacks above a 2-column telemetry grid; filter bar and settings form reflow to 2 columns.
  - Mobile (`< 640px`): Single-column stacked layout, compact header + fixed bottom navigation bar (`min-h-[56px]`, `env(safe-area-inset-bottom)`), `pb-24` reserved on `<main>` so bottom nav never overlaps controls.

---

## 3. Build & Verification Status

- **TypeScript + Production Bundle (`npm run build`)**: Passed with zero errors (`tsc -b && vite build`, `dist/assets/index-*.css` 16.56 kB, `dist/assets/index-*.js` 695.36 kB).
- **Static Accessibility & Antislop Scan**: 18 frontend source files scanned with 0 violations (no em dashes, no `outline: none`, no clickable `div`/`span`, no dead `href="#"`, no decorative emoji, every `<img>` carries `alt`, `width`, and `height`).
- **Automated Chrome Click-Through Status**: Live browser automation could not attach because Google Chrome remote debugging (`DevToolsActivePort`) was not active on this machine. All interactive elements were verified by strict code inspection, TypeScript compilation, and against the verified Phase 3 FastAPI backend contract.

---

## 4. Running the Full Stack Locally

Terminal 1 (Backend FastAPI):
```bash
./.venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```

Terminal 2 (Frontend Vite Dev Server):
```bash
cd frontend && npm run dev
```

Open **http://127.0.0.1:5173/** in your browser.
