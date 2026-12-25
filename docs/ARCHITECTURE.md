# System Architecture — Street Waste Detection (MVP)

**Status:** Finalized MVP Architecture  
**Last Updated:** 2026-12-25

---

## 1. Architectural Overview

The MVP uses a **Lightweight Modular Monolith** with an **in-process background job runner backed by persistent SQLite state**. Heavy external infrastructure (Redis, Celery, PostGIS, S3, Docker orchestration) is omitted while strict module interfaces preserve clean upgrade paths.

```text
┌────────────────────────────────────────────────────────────────────────┐
│                       FRONTEND (React + TS + Vite)                     │
│  Upload Form │ Job Status & Retry │ Leaflet Map │ Task Detail Drawer   │
└────────────────────────────────┬───────────────────────────────────────┘
                                 │ HTTP / REST (JSON + multipart upload)
┌────────────────────────────────▼───────────────────────────────────────┐
│                    BACKEND API (FastAPI + SQLAlchemy)                  │
│  ┌──────────────┐  ┌────────────────┐  ┌────────────┐  ┌────────────┐  │
│  │  API Routes  │  │  Job Runner &  │  │ Cleanup    │  │  Media     │  │
│  │  & Validation│  │  Recovery      │  │ Task Engine│  │  Storage   │  │
│  └──────┬───────┘  └───────┬────────┘  └─────┬──────┘  └─────┬──────┘  │
│         │                  │ (invokes pure   │               │         │
│         │                  │  Python module) │               │         │
│         │                  ▼                 │               │         │
│         │         ┌──────────────────┐       │               │         │
│         │         │    CV MODULE     │       │               │         │
│         │         │  • Frame/PTS     │       │               │         │
│         │         │  • GPS Sync      │       │               │         │
│         │         │  • BaseDetector  │       │               │         │
│         │         │    (mock | real) │       │               │         │
│         │         │  (NO DB WRITES!) │       │               │         │
│         │         └────────┬─────────┘       │               │         │
│         │                  │ returns DTOs    │               │         │
│         ▼                  ▼                 ▼               ▼         │
│  ┌────────────────────────────────────────────┐    ┌────────────────┐  │
│  │         SQLite Database (app.db)           │    │ Local Disk     │  │
│  │  jobs │ videos │ gps_points │ detections   │    │ ./data/media/  │  │
│  │  cleanup_tasks                             │    │ videos/ crops/ │  │
│  └────────────────────────────────────────────┘    └────────────────┘  │
└────────────────────────────────────────────────────────────────────────┘
```

### Core Architectural Invariants
1. **CV Module Isolation:** The CV module (`cv_pipeline/`) accepts file paths + configuration and returns structured Pydantic/JSON DTOs conforming to the shared contract. **It must never import SQLAlchemy or write directly to SQLite.**
2. **Persistent Job Truth:** SQLite is the single source of truth for job status (`QUEUED`, `PROCESSING`, `COMPLETED`, `FAILED`). In-memory task handles are never the only record of job state.
3. **Mode Parity:** Both `mock` and `real` detectors implement `BaseDetector` and produce the exact same detection result schema, differentiated strictly by provenance fields (`detection_mode`, `is_mock`, `model_name`, `model_version`).
4. **Honest Provenance:** Synthetic GPS coordinates always retain `is_synthetic = true` and `gps_source = "synthetic_csv"` from ingestion through the API to the Leaflet map popup.

---

## 2. Project Directory Structure

```text
street-waste-detection/
├── docs/                          # Architecture, contracts, planning (Tech Lead)
│   ├── MVP_SCOPE.md
│   ├── ARCHITECTURE.md
│   ├── API_CONTRACT.md
│   ├── DATA_MODEL.md
│   ├── AGENT_WORKFLOW.md
│   ├── ACCEPTANCE_CRITERIA.md
│   └── IMPLEMENTATION_PLAN.md
├── contracts/                     # Shared frozen schemas (Tech Lead)
│   ├── openapi.yaml
│   ├── taxonomy.json
│   └── schemas/
│       ├── detection_result.schema.json
│       ├── gps_track.schema.json
│       └── error_response.schema.json
├── backend/                       # FastAPI, DB, Task Engine, Storage (Backend Agent)
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py                # FastAPI app, startup recovery hook
│   │   ├── config.py              # Env settings, paths, limits
│   │   ├── api/                   # Route handlers (videos, jobs, detections, tasks, media)
│   │   ├── db/                    # SQLAlchemy models, session, schema init
│   │   ├── services/              # Job runner, ingestion, task grouping, cleanup lifecycle
│   │   └── storage/               # MediaStorage interface + LocalMediaStorage
│   └── tests/
├── cv_pipeline/                   # Pure Python CV & sync module (CV Agent)
│   ├── README.md
│   ├── video_reader.py            # PTS-aware frame sampling
│   ├── gps_sync.py                # UTC CSV parsing, offset, linear interpolation
│   ├── detector_base.py           # Replaceable BaseDetector interface
│   ├── mock_detector.py           # Deterministic mock implementation
│   ├── yolo_detector.py           # Real YOLO implementation + class mapping
│   ├── cropper.py                 # Annotated evidence JPEG generator
│   ├── pipeline.py                # Orchestrates sync -> detect -> crop -> DTO output
│   └── tests/
├── frontend/                      # React + TS + Vite + Leaflet (Frontend Agent)
│   ├── package.json
│   ├── src/
│   │   ├── api/                   # Typed REST client
│   │   ├── types/                 # Contract-matching TypeScript interfaces
│   │   ├── components/            # UploadForm, JobList, MapView, TaskDrawer, Badges
│   │   └── App.tsx
│   └── tests/
├── tests/                         # Cross-module QA tests & fixtures (QA Agent)
│   ├── fixtures/
│   │   └── synthetic_sample/      # Deterministic test MP4 + synthetic UTC CSV + expected mock output
│   ├── contract/                  # Schema validation tests
│   └── e2e/                       # End-to-end API, restart/retry, and UI tests
├── data/                          # Runtime local data (gitignored)
│   ├── app.db
│   └── media/
│       ├── videos/
│       ├── gps/
│       └── crops/
├── .env.example                   # Root config template (Tech Lead)
├── .gitignore                     # Root gitignore (Tech Lead)
└── README.md                      # Setup & run instructions (Tech Lead)
```

---

## 3. Background Processing, Restart Limitations & Safe Retry

### How Jobs Run in MVP
1. `POST /api/videos` validates uploads, saves raw files to `./data/media/`, inserts `Video`, `GpsPoint[]`, and `UploadJob` (`status = "QUEUED"`, `attempt_count = 0`) inside a single SQLite transaction.
2. FastAPI schedules `run_processing_job(job_id)` via `BackgroundTasks` (single-process background executor).
3. The worker atomically transitions the job from `QUEUED` → `PROCESSING`, increments `attempt_count`, records `started_at`, and runs the CV pipeline.
4. On completion, the backend persists `FrameDetection[]`, runs candidate task grouping, updates `UploadJob` to `COMPLETED` (`completed_at`), and clears `error_message`.
5. On exception, the backend rolls back partial detection writes for that attempt, sets `UploadJob` to `FAILED`, stores `error_code` and `error_message`, and logs details.

### Process-Restart Limitations (Explicitly Documented)
Because MVP uses in-process FastAPI `BackgroundTasks` instead of Redis/Celery:
- If the backend process crashes, is killed (`SIGKILL`), or restarts **while a job is in `PROCESSING`**, execution stops immediately and no external broker will auto-resume it.
- On startup, a SQLite recovery hook runs:
  - Any job left in `PROCESSING` is transitioned to `FAILED` with `error_code = "PROCESS_RESTARTED"` and `error_message = "Server restarted while job was running. Retry to reprocess."`.
  - Any job left in `QUEUED` (not yet started before shutdown) is either transitioned to `FAILED` (`error_code = "PROCESS_RESTARTED"`) or explicitly marked ready for retry/pickup. **MVP default:** mark `QUEUED` jobs interrupted on shutdown as `FAILED` (`PROCESS_RESTARTED`) or re-enqueue them automatically on startup if desired—explicitly keeping startup deterministic and observable.

### Safe Retry Mechanism
- Endpoint: `POST /api/jobs/{job_id}/retry`
- Allowed only when `status == "FAILED"` (returns `409 Conflict` if `QUEUED`, `PROCESSING`, or `COMPLETED`).
- Idempotency & cleanup before re-running:
  1. Delete any uncommitted/stale `FrameDetection` rows and unreferenced crop files created by the previous failed attempt for this `job_id`.
  2. Reset `status = "QUEUED"`, `error_code = NULL`, `error_message = NULL`, `started_at = NULL`, `completed_at = NULL` (preserving `attempt_count` history).
  3. Re-dispatch `run_processing_job(job_id)`.
- Result: Retrying a failed job never duplicates previous partial detections or corrupts `cleanup_tasks`.

---

## 4. Video PTS & UTC GPS Synchronization Design

1. **Video Start Time (`video_start_utc`):**
   - Priority 1: User-supplied `video_start_utc` form field (explicit UTC ISO 8601).
   - Priority 2: Container `creation_time` metadata parsed via FFprobe/OpenCV if clearly UTC.
   - If neither is available, reject upload with `422 MISSING_VIDEO_START_TIME`.
2. **Frame Timestamp Extraction:**
   - Preferred: Actual frame Presentation Timestamp (`PTS`) converted to elapsed seconds (`frame_pts_sec`).
   - Fallback: `frame_index / reported_fps` only when PTS is unavailable or non-monotonic.
   - Every sampled frame records `timestamp_source` (`"pts"` or `"fps_fallback"`).
3. **UTC Alignment Formula:**
   ```text
   frame_utc = video_start_utc + timedelta(seconds=frame_pts_sec + gps_time_offset_sec)
   ```
   - `gps_time_offset_sec` defaults to `0.0` and is stored on the `UploadJob` record for full reproducibility.
4. **Linear Interpolation:**
   - Given sorted UTC GPS points `[(t0, lat0, lon0), ..., (tn, latn, lonn)]`:
     - If `frame_utc` falls between `ti` and `t(i+1)` (and gap `<= max_gps_gap_sec`, default `10.0s`), linearly interpolate `lat` and `lon` and mark `gps_match_status = "interpolated"`.
     - If `frame_utc == ti`, use exact point and mark `gps_match_status = "exact"`.
     - If outside track bounds or inside a gap `> max_gps_gap_sec`, **do not invent `(0, 0)`**; mark `gps_match_status = "unmatched"` (skip or flag frame depending on configuration).

---

## 5. CV Module & Replaceable Detector Design

```python
class BaseDetector(Protocol):
    mode: Literal["mock", "real"]
    model_name: str
    model_version: str

    def detect(self, frame_image: np.ndarray, context: FrameContext) -> list[RawDetection]:
        ...
```

- **`MockDetector` (`mode="mock"`):** Returns deterministic detections defined by a fixture rule (e.g., predictable frame indices, classes, bounding boxes, and confidences). Always sets `is_mock = True`.
- **`YoloDetector` (`mode="real"`):** Lazy-loads configured Ultralytics YOLO weights, maps raw class labels to the 4 MVP classes (or marks unmapped objects ignored), and filters by `confidence_threshold` (default `0.35`). Always sets `is_mock = False`, recording exact `model_name` and `model_version`.
- **Policy Caveat:** `YoloDetector` outputs a `policy_review_required: true` flag because generic pretrained weights cannot guarantee exclusion of objects in bins, held by pedestrians, or displayed in shops.

---

## 6. Basic Candidate Task Grouping (Best-Effort Deduplication)

- When the backend persists a new `FrameDetection` with valid GPS coordinates:
  1. Query existing `CleanupTask` rows where `status IN ('OPEN', 'IN_PROGRESS')` and `primary_class == detection.waste_class`.
  2. If a task exists within `dedup_radius_meters` (default `10.0m`, Haversine distance):
     - Link `detection.cleanup_task_id = existing_task.id` as additional evidence.
     - Increment `existing_task.detection_count` and update `last_seen_utc`.
  3. Otherwise:
     - Create a new `CleanupTask` (`status = "OPEN"`, `is_synthetic_gps = video.is_synthetic_gps`, `is_mock = detection.is_mock`).
- **Never** auto-merge into `RESOLVED` or `DISMISSED` tasks.
- **Explicit Limitation:** Simple spatial radius grouping does **not** guarantee duplicate elimination. GPS noise, opposite-lane passes, and camera-to-object offsets can still cause false merges or false splits.

---

## 7. File Storage & Access Security Rules

All local files live inside a single configured root directory (`DATA_MEDIA_ROOT`, e.g., `./data/media/`):
- `videos/<video_uuid>.mp4`
- `gps/<video_uuid>.csv`
- `crops/<job_uuid>/<detection_uuid>.jpg`

Security rules enforced by `LocalMediaStorage`:
1. **No user-supplied filenames on disk:** Generate UUIDv4 filenames; store the sanitized original filename only as display metadata in SQLite.
2. **Allowlisted extensions & MIME validation:** Accept only `.mp4` (video) and `.csv` (GPS); enforce configurable max upload sizes (default: 200 MB video, 10 MB CSV).
3. **Path traversal prevention:** Resolve every requested path with `Path.resolve()` and assert `resolved_path.is_relative_to(DATA_MEDIA_ROOT.resolve())`. Reject any `..`, null bytes, or absolute paths with HTTP `400`/`403`.
4. **Controlled media serving:** Do **not** mount raw `./data/` as an open directory listing. Serve cropped evidence images strictly via `GET /api/media/crops/{detection_id}` (looking up the relative key from SQLite, not trusting raw client file paths).
5. **Cleanup on validation failure:** Remove partially written upload files if validation or DB commit fails.
