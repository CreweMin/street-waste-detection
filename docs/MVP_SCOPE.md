# MVP Scope — Street Waste Detection

**Status:** Finalized MVP Planning Baseline  
**Owner:** Product Owner / Technical Lead  
**Last Updated:** 2026-12-25

---

## 1. Purpose

This document defines the exact boundaries, confirmed product decisions, detection policy, and explicit non-goals for the **Street Waste Detection** Minimum Viable Product (MVP). Its goal is to prove the full end-to-end engineering pipeline—from video/GPS ingestion to map visualization and cleanup task tracking—using a lightweight, maintainable stack.

---

## 2. Confirmed Product Decisions

### 2.1 Input Data
- **Video:** Public road-scene `.mp4` videos (H.264 recommended, non-360°).
- **GPS Track:** Synthetic `.csv` file generated along the video timeline.
- **Timestamp Standard:** GPS timestamps use **UTC** (ISO 8601, e.g., `2026-12-25T08:00:00Z`).
- **Frame Timing:** Video processing reads actual **presentation timestamps (PTS)** where available (never blindly assuming constant frame rate `frame_index / fps`). If a container lacks reliable PTS, the pipeline must fall back explicitly and record `timestamp_source = "fps_fallback"`.
- **Time Offset:** `gps_time_offset_sec` defaults to `0.0` and must remain configurable per upload/job to align video UTC start time with GPS UTC timestamps.
- **Synthetic Data Labeling:** All synthetic GPS records must carry explicit provenance flags (`is_synthetic = true`, `gps_source = "synthetic_csv"`) and **must never be presented as real-world positioning accuracy** in the API, database, UI, or test reports.

### 2.2 Detection Classes
Exactly four canonical waste classes are supported in MVP:
1. `plastic_bottle`
2. `cardboard`
3. `plastic_bag`
4. `other_litter`

### 2.3 Detection Policy
**In-policy litter:** Only objects discarded on public roads, sidewalks, or public ground surfaces qualify as litter.

**Explicit exclusions:**
- Objects inside trash bins or dumpsters.
- Objects held or carried by pedestrians.
- Products displayed by shops or outdoor stalls.
- Objects clearly being used normally (e.g., a parked bike basket bottle, a person carrying a shopping bag).

> **Model Limitation Notice:** A generic pretrained YOLO model (e.g., COCO-pretrained weights) does **not** natively understand scene context such as "discarded on ground" versus "held by pedestrian" or "displayed by a shop," nor does it contain native classes for `cardboard`, `plastic_bag`, or `other_litter`. Class mapping and confidence filtering in `real` mode are **baseline heuristics only**. Reliable enforcement of the litter policy requires future custom fine-tuning, contextual filtering, or human review.

### 2.4 Detection Modes
The CV pipeline must implement two modes sharing the **exact same output contract**:

| Mode | Purpose | Provenance Fields | Restrictions |
|---|---|---|---|
| `mock` | Deterministic, predefined detections for software integration, CI, and UI testing. | `detection_mode: "mock"`, `model_name: "mock-detector"`, `model_version: "1.0.0"`, `is_mock: true` | **Must never** be represented as real AI inference results. UI must visibly badge mock detections. |
| `real` | Actual YOLO inference behind a replaceable detector interface. | `detection_mode: "real"`, `model_name: "<e.g. yolov8n>"`, `model_version: "<weights/version>"`, `is_mock: false` | Model name, version, and class-mapping policy must be recorded with every detection run. |

---

## 3. In Scope for MVP

1. **Ingestion:** Upload a road-scene `.mp4` video and a companion synthetic GPS `.csv` file with UTC timestamps and optional `gps_time_offset_sec` and `detection_mode` (`mock` or `real`).
2. **Validation:** Validate file extensions, size limits, video readability, CSV schema, UTC timestamp format, GPS coordinate ranges, and video/GPS timeline overlap.
3. **Persistent Background Processing:** Track job state in SQLite (`QUEUED` → `PROCESSING` → `COMPLETED` / `FAILED`), survive process restarts safely (marking interrupted jobs `FAILED`), and support safe retry.
4. **Frame & GPS Synchronization:** Extract frames at a configurable sample interval (default `1.0` second) using PTS where available, align with UTC video start time + `gps_time_offset_sec`, and linearly interpolate `(lat, lon)`.
5. **Detection (Dual Mode):** Execute `mock` or `real` detection behind a replaceable `BaseDetector` interface returning contract-compliant structured results (no direct DB writes from the CV module).
6. **Evidence Storage:** Save annotated/cropped evidence images locally with strict path-traversal protections and controlled serving routes.
7. **Basic Deduplication Heuristic:** Attach repeated detections of the same class within a configurable distance (`default 10m`) and active task state (`OPEN` / `IN_PROGRESS`) to an existing candidate task instead of creating duplicate tasks. Never claim this guarantees zero duplicates.
8. **Web Map & Operations UI:** React + TypeScript + Vite + Leaflet UI showing:
   - Upload form (video, GPS CSV, UTC start time override if needed, offset, mode selector).
   - Job status list with retry action for `FAILED` jobs.
   - Interactive Leaflet map with markers colored by task status and clear badges for **Synthetic GPS** and **Mock Mode**.
   - Detection detail panel displaying cropped evidence image, class, confidence, timestamp, mode/model metadata, and GPS provenance.
   - Cleanup task lifecycle controls (`OPEN` → `IN_PROGRESS` → `RESOLVED` or `DISMISSED`).

---

## 4. Explicitly Out of Scope (Post-MVP)

The following are deliberately excluded from MVP:
- Redis, Celery, or distributed worker queues.
- PostgreSQL / PostGIS.
- Cloud object storage (AWS S3, GCS, Azure Blob) or MinIO.
- User authentication, accounts, or role-based access control (RBAC).
- Custom model training, fine-tuning, or active-learning pipelines.
- Real-time / live dashcam video streaming.
- Automated crew routing, dispatch optimization, or SLA notifications.
- Automated face/license-plate blurring (use public/non-sensitive test clips during MVP).
- Automated multi-task merge UI (MVP uses `DISMISSED` for manual duplicate/false-positive triage).
- Claims of real-world GPS accuracy or curb-level object projection.

---

## 5. MVP Technology Constraints

| Layer | Technology | Rationale |
|---|---|---|
| Language (Backend & CV) | Python 3.11+ | Single language across API, job runner, and CV module |
| API Framework | FastAPI + Pydantic v2 | Strong typing, OpenAPI contract generation, `BackgroundTasks` |
| Database | SQLite + SQLAlchemy 2.0 | Zero-infra single-file database with persistent job/task state |
| Frontend | React + TypeScript + Vite | Fast, typed SPA matching OpenAPI contracts |
| Web Map | Leaflet (+ OpenStreetMap tiles) | Lightweight, zero API-key requirement for MVP |
| File Storage | Local filesystem (`./data/media/`) | Simple local development behind a `MediaStorage` interface |
| CV Inference | YOLO behind `BaseDetector` interface | Swappable weights and deterministic `mock` mode |

---

## 6. Relationship to Previous Architecture Review

- **Repository check:** The repository currently has no commits and no source files, so there are no code conflicts.
- **Adjustment from Architecture Review #2:** Review #2 suggested defaulting to relative `elapsed_sec` timestamps for MVP. The Product Owner explicitly decided to use **UTC timestamps** in the synthetic GPS CSV with a configurable `gps_time_offset_sec` (default `0.0`). This plan honors the Product Owner's decision and handles video-to-UTC alignment explicitly via `video_start_utc` metadata (read from MP4 metadata when present, or supplied/required on upload when missing).
