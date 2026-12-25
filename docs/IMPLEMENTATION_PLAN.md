# Implementation Plan — Street Waste Detection (MVP)

**Status:** Ready for Product Owner Approval (Implementation Not Started)  
**Last Updated:** 2026-12-25

---

## 1. Milestone Breakdown & Dependencies

Work is organized into small, independently testable milestones grouped behind explicit **Human Approval Gates**.

```text
M0 (Contracts & Root Setup)
   │
   ▼ [GATE 1: Approve Contracts & Fixtures]
   ├──► M1 (QA: Synthetic Fixture)
   ├──► M2 (Backend: DB + Upload + MediaStorage) ──► M3 (Backend: Job Runner, Recovery & Retry)
   └──► M4 (CV: PTS + UTC GPS Sync + MockDetector) ──► M5 (CV: Real YOLO Detector + Cropper)
   │
   ▼ [GATE 2: Verify First Vertical Slice (Mock Mode E2E)]
M6 (Integration: Backend + CV Mock Pipeline + Task Grouping)
   │
   ▼
M7 (Frontend: Upload, Jobs/Retry, Leaflet Map & Task Drawer)
   │
   ▼ [GATE 3: Verify Full MVP (Mock + Real Smoke Test)]
M8 (QA: Full Acceptance Suite & Real-Model Limitations Report)
```

| Milestone | Deliverable | Owner | Depends On | Independently Testable Output |
|---|---|---|---|---|
| **M0** | Frozen `contracts/` (`openapi.yaml`, JSON schemas, `taxonomy.json`), `.gitignore`, `.env.example`, `README.md` skeleton | Technical Lead | Docs approved | Valid OpenAPI & JSON schemas |
| **M1** | Deterministic test fixture: short public road-scene MP4 + matching synthetic UTC CSV + expected mock output | QA Agent | M0 | Fixture metadata verified |
| **M2** | SQLite/SQLAlchemy models, `LocalMediaStorage` (with traversal checks), `POST /api/videos`, `GET /api/videos`, validation errors | Backend Agent | M0 | Upload & validation tests (`T1, T2, T10`) |
| **M3** | Persistent job state transitions, startup recovery (`PROCESS_RESTARTED`), `POST /api/jobs/{id}/retry`, task lifecycle API | Backend Agent | M2 | Job/task lifecycle & restart tests (`T7, T8, T12`) |
| **M4** | `cv_pipeline/`: PTS-aware video reader, UTC GPS CSV parser + offset + linear interpolation, `BaseDetector`, `MockDetector` | CV Agent | M0, M1 | Sync & mock contract tests (`T3, T4, T5`) |
| **M5** | `YoloDetector` behind `BaseDetector`, class mapping, `model_name`/`model_version` provenance, annotated JPEG cropper | CV Agent | M4 | Real inference smoke test (`T6`) |
| **M6** | Backend invokes `cv_pipeline/` (mock mode first, then real), persists detections, runs basic `10m` candidate task grouping | Backend Agent | M3, M4 | Headless E2E pipeline (`POST /videos` → `GET /tasks`) |
| **M7** | React + TS + Vite + Leaflet UI: upload form, job status & retry, map markers, evidence drawer, synthetic/mock badges | Frontend Agent | M0 (can start with mocks), M6 | Interactive browser UI (`T9`) |
| **M8** | Full QA run across `T1`–`T12`, contract validation, restart/retry verification, honest report separating software/synthetic/real results | QA Agent | M5, M6, M7 | Signed MVP acceptance report |

---

## 2. Human Approval Gates

| Gate | Trigger | Product Owner Reviews & Approves |
|---|---|---|
| **Gate 0 (Now)** | After planning docs are written | Scope, UTC GPS assumption, 4 classes, detection policy, MVP stack, milestones. |
| **Gate 1 (Contracts)** | After M0 | Frozen `contracts/openapi.yaml`, JSON schemas, and root config before launching specialist agents. |
| **Gate 2 (Vertical Slice)** | After M6 (Mock Mode E2E) | Confirmed end-to-end flow: upload MP4 + synthetic CSV → SQLite job → mock detections → crop image → `OPEN` task. |
| **Gate 3 (Final MVP)** | After M8 | Test results (`T1`–`T12`), visible synthetic/mock warnings, honest real-model limitations report. |

---

## 3. Recommended First Vertical Slice

Before building the full UI or real YOLO tuning, execute this minimal end-to-end slice:

> **Vertical Slice 1 (`M0 → M1 → M2 → M3 → M4 → M6` in `mock` mode):**  
> Upload 1 short MP4 + 1 matching synthetic UTC CSV via `POST /api/videos` → SQLite persists `QUEUED` job → background worker runs `cv_pipeline` in **`mock` mode** (using PTS + UTC interpolation + cropper) → persists detections + creates 1+ `OPEN` cleanup tasks → verified via `GET /api/jobs/{id}`, `GET /api/tasks`, and `GET /api/media/crops/{detection_id}`.

This validates the riskiest plumbing (file validation, PTS/UTC math, CV-to-Backend contract, SQLite persistence, safe retry) in the shortest possible time.

---

## 4. Unresolved Assumptions & Technical Risks

| # | Item | Type | Risk / Impact | Mitigation |
|---|---|---|---|---|
| **A1** | MP4 containers may lack UTC `creation_time` metadata | Assumption | Video-to-GPS UTC alignment fails without an anchor time | Require `video_start_utc` form input whenever metadata is missing (`422 MISSING_VIDEO_START_TIME`). |
| **A2** | Public road-scene MP4 codec & PTS reliability | Assumption | Some MP4s use VFR or non-monotonic PTS | Use actual PTS when valid; fall back explicitly and record `timestamp_source="fps_fallback"`. |
| **R1** | Generic pretrained YOLO cannot enforce the litter policy | Technical Risk | False positives on trash bins, held items, or shop displays | Record `policy_review_required=true`, document limitation prominently, provide manual `DISMISSED` triage. |
| **R2** | Simple `10m` deduplication cannot guarantee zero duplicates | Technical Risk | False merges (adjacent piles) or false splits (camera offset / opposite lanes) | Never merge into `RESOLVED`/`DISMISSED` tasks; keep raw detection evidence linked; measure duplicate rate honestly. |
| **R3** | In-process `BackgroundTasks` stops on process restart | Technical Risk | Interrupted jobs stay stuck if unhandled | Startup recovery transitions `PROCESSING` → `FAILED` (`PROCESS_RESTARTED`) + idempotent retry endpoint. |
| **R4** | YOLO CPU inference latency & memory | Technical Risk | Slow processing on large/high-res videos | Sample at 1 FPS default, use lightweight model (e.g., `yolov8n`) behind `BaseDetector`, keep `mock` mode for fast tests. |
| **R5** | Synthetic GPS misinterpretation | Product Risk | Stakeholders might mistake synthetic map pins for real accuracy | Mandatory `is_synthetic_gps=true` field in DB/API and persistent visible badge in UI. |
