# Street Waste Detection — Frontend (MVP)

React + TypeScript + Vite + Leaflet single-page application for uploading road-scene `.mp4` videos paired with synthetic UTC GPS `.csv` tracks, monitoring processing jobs, inspecting candidate cleanup tasks on a map, and managing cleanup task lifecycles.

## Provenance & Limitations Notices

- **Synthetic GPS:** All uploaded GPS CSV tracks carry `is_synthetic_gps = true` and `gps_source = "synthetic_csv"`. The UI persistently displays **SYNTHETIC GPS** badges and banners; coordinates must **never** be presented as real-world positioning accuracy.
- **Mock vs. Real Mode:** `mock` mode (`is_mock = true`) produces deterministic test detections and is always badged **MOCK MODE**. `real` mode invokes a generic pretrained YOLO baseline behind `BaseDetector`, which cannot natively enforce all litter policy exclusions (bins, pedestrians, shop displays), so detections are flagged **Policy Review Required**.

## Contract Alignment

All API types and transitions mirror the frozen contracts:
- `../contracts/openapi.yaml`
- `../contracts/taxonomy.json`

## Prerequisites

- Node.js 20+ (verified locally with Node `v23.11.0`, npm `10.9.2`)
- Running backend API on `http://localhost:8000` (Vite proxies `/api` → `http://localhost:8000`)

## Setup & Development

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

## Type-Checking & Production Build

```bash
npm run typecheck
npm run build
npm run preview
```

## Directory Layout

```text
frontend/
├── index.html
├── package.json
├── tsconfig.json
├── vite.config.ts          # Proxies /api -> http://localhost:8000
└── src/
    ├── main.tsx
    ├── App.tsx
    ├── styles.css
    ├── vite-env.d.ts
    ├── api/
    │   └── client.ts       # Typed REST client + ErrorResponse parsing
    ├── types/
    │   └── api.ts          # OpenAPI & taxonomy TypeScript types
    └── components/
        ├── Badges.tsx      # Provenance & status badges
        ├── UploadForm.tsx  # Multipart .mp4 + synthetic .csv upload
        ├── JobList.tsx     # Job monitor + Retry for FAILED jobs
        ├── MapView.tsx     # Leaflet + OpenStreetMap task markers
        └── TaskDrawer.tsx  # Evidence crop, metadata, lifecycle controls
```
