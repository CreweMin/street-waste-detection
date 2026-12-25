# MVP Acceptance Verification & Honest Limitations Report (Milestone M8)

**Date:** 2026-12-25  
**Baseline Commit:** `35fad0c` (Milestones M0–M7)  
**Author:** QA Agent  
**Governance Reference:** `docs/ACCEPTANCE_CRITERIA.md`, `docs/AGENT_WORKFLOW.md`

---

## 1. Executive Summary & Gate 3 Recommendation

**Recommendation: CONDITIONAL SIGN-OFF (Pending Networked Runtime Verification)**

All offline-runnable contract, CV pipeline, and pure-Python backend unit tests pass **74 / 74 (100%)**, and the previously raised M0 contract drift Change Request (`PROCESS_RESTARTED` missing from `contracts/schemas/error_response.schema.json`) is **resolved and verified** against both `contracts/schemas/error_response.schema.json` and `contracts/openapi.yaml`.

Because this QA verification sandbox is offline and lacks `fastapi`, `sqlalchemy`, `httpx`, `pytest`, `node`/`npm`, and `ultralytics`, live HTTP/SQLite API integration tests, frontend TypeScript/Vite build + Playwright/Leaflet visual checks, and real YOLO weight inference could **not** be executed here. Final Gate 3 sign-off requires running the networked commands listed in Section 6.

---

## 2. Offline Test Execution Summary

| Suite | Command | Result |
|---|---|---|
| M0/M1 Contract & Fixture | `python3 tests/contract/test_m0_m1_contracts.py` | **9 / 9 PASS** (`0.293s`, 0 expected failures) |
| CV Pipeline Unit | `python3 -m unittest discover -s cv_pipeline/tests -v` | **24 / 24 PASS** (`0.114s`) |
| Backend Pure-Python Unit | `cd backend && python3 -m unittest tests.test_storage tests.test_validation tests.test_lifecycle tests.test_grouping -v` | **41 / 41 PASS** (`0.012s`) |
| **Total Executed Offline** | | **74 / 74 PASS** |

### Not Runnable in Offline Sandbox
- `backend/tests/test_api.py`, `backend/tests/test_api_m3.py`, `backend/tests/test_pipeline_integration.py` (require `fastapi`, `sqlalchemy`, `httpx`, `python-multipart`).
- Frontend `npm install && npm run build` and Leaflet browser E2E check (offline env; no `node_modules`).
- Real `ultralytics` YOLO inference smoke run (missing `ultralytics` package and model weights).

---

## 3. Evaluation by the 4 Mandatory Categories

Per `docs/ACCEPTANCE_CRITERIA.md`, results are strictly separated so synthetic/mock passes are never conflated with real-world accuracy:

### Category 1: Software Integration Correctness
- **Status:** Partially Verified (`PASS (unit/contract)` for storage, validation, lifecycle transitions, dedup grouping, mock detector provenance, and schema/TS enum parity; `NOT RUN` for live FastAPI/SQLite/UI).
- **Verified:**
  - `contracts/taxonomy.json`, `contracts/schemas/*.json`, and `contracts/openapi.yaml` are internally consistent, including `PROCESS_RESTARTED`.
  - `frontend/src/types/api.ts` matches all 7 taxonomy enum arrays (`WASTE_CLASSES`, `DETECTION_MODES`, `JOB_STATUSES`, `TASK_STATUSES`, `GPS_MATCH_STATUSES`, `TIMESTAMP_SOURCES`, `ERROR_CODES`).
  - Provenance badges (`SYNTHETIC GPS`, `MOCK MODE`, `REAL MODE`, `Policy Review Required`) are present in `frontend/src/components/` (`Badges.tsx`, `MapView.tsx`, `TaskDrawer.tsx`, `UploadForm.tsx`).
  - `cv_pipeline` contains zero forbidden imports (no `sqlite3`, `fastapi`, or `sqlalchemy` coupling).
  - Path traversal and symlink escape protections pass unit verification in both `backend/tests/test_storage.py` and `cv_pipeline/tests/test_cropper.py`.
- **Does NOT Prove:** Real-world GPS accuracy or real AI detection quality.

### Category 2: Synthetic-Data Algorithm Accuracy
- **Status:** **PASS (unit/contract)**
- **Verified:**
  - PTS-aware frame sampling and `fps_fallback` on missing or non-monotonic PTS (`cv_pipeline/tests/test_video_reader.py`).
  - UTC alignment with `gps_time_offset_sec` values `0.0`, `+5.0`, `-5.0`, and zero-overlap `GPS_TIMELINE_MISMATCH` rejection (`cv_pipeline/tests/test_gps_sync.py`).
  - Linear GPS interpolation on synthetic UTC tracks within `<= 0.5m` (Haversine); out-of-range or gap-exceeded frames return `unmatched` with `NULL`/`None` coordinates (never `(0, 0)`).
  - `tests/fixtures/synthetic_sample/expected_mock_result.json` validates against `sample_gps.csv` (`exact` and `interpolated` points within `<= 0.5m`).
- **Does NOT Prove:** Real-world GPS positioning accuracy under urban canyons, drift, or camera-to-curb offset.

### Category 3: Real-World GPS Accuracy
- **Status:** **OUT OF SCOPE for MVP**
- All MVP GPS inputs use synthetic UTC CSV tracks explicitly tagged `gps_source="synthetic_csv"` and `is_synthetic=true`. No field GPS accuracy claim is made.

### Category 4: Real Model Detection Quality
- **Status:** **NOT RUN (offline env missing `ultralytics`) — Known Limitations Documented**
- **Verified (Unit / Mocked Boundary Only):** `cv_pipeline/tests/test_yolo_detector.py` verifies protocol compliance, class mapping, confidence filtering, provenance invariants (`is_mock=false`, `policy_review_required=true`), and confirms that missing `ultralytics` raises an explicit error and **never silently falls back to `mock`**.
- **Honest Limitations:**
  - Pretrained generic YOLO weights have **not** been benchmarked on real street waste footage in this MVP.
  - Generic pretrained YOLO cannot reliably distinguish **discarded litter** from **bins, held items, bags carried by pedestrians, or shop displays** — hence `policy_review_required=true` is mandatory for all `real` mode outputs.
  - `mock` mode results (`mock-detector`) provide **zero** evidence of real AI detection quality.

---

## 4. MVP Test Matrix Status (T1–T12)

| # | Test Area | Category | Status | Evidence / Notes |
|---|---|---|---|---|
| **T1** | Video upload & validation | Software Integration | `PASS (unit/contract)` | `backend/tests/test_validation.py` passes (ext, MIME, empty, oversize). Live HTTP `202`/`400`/`413` & orphan DB check `NOT RUN` (needs `fastapi`/`sqlalchemy`). |
| **T2** | GPS CSV validation | Software Integration | `PASS (unit/contract)` | `backend/tests/test_validation.py` & `cv_pipeline/tests/test_gps_sync.py` pass (missing cols, extra col, non-UTC, out-of-range coords). Live HTTP `400` `NOT RUN`. |
| **T3** | UTC timestamp alignment | Synthetic Algorithm | `PASS (unit/contract)` | `cv_pipeline/tests/test_gps_sync.py::TestT3UtcAlignment` passes (`0.0`, `+5.0`, `-5.0`, zero-overlap mismatch). |
| **T4** | Synthetic GPS interpolation | Synthetic Algorithm | `PASS (unit/contract)` | `cv_pipeline/tests/test_gps_sync.py::TestT4GpsMatchingAndInterpolation` & M1 fixture test pass (`<= 0.5m` Haversine, `unmatched` => `None`). |
| **T5** | Mock detection | Software Integration | `PASS (unit/contract)` | `cv_pipeline/tests/test_mock_pipeline.py` & M1 `expected_mock_result.json` pass (`is_mock=true`, `model_name="mock-detector"`). Live UI badge render `NOT RUN`. |
| **T6** | Real model inference | Real Model Quality *(Smoke)* | `NOT RUN (offline env missing deps)` | Unit tests verify `YoloDetector` contract and no-fallback error when `ultralytics` is absent. Actual YOLO inference & accuracy smoke run require networked install. |
| **T7** | Database persistence | Software Integration | `NOT RUN (offline env missing deps)` | SQLAlchemy/SQLite persistence across restart requires `sqlalchemy`/`fastapi` (`backend/tests/test_api.py`, `test_api_m3.py`). |
| **T8** | Cleanup task lifecycle | Software Integration | `PASS (unit/contract)` | `backend/tests/test_lifecycle.py` & `test_grouping.py` pass (transitions, notes, 10m dedup, `RESOLVED`/`DISMISSED` non-merge, no mock/real mixing). Live HTTP `409` `NOT RUN`. |
| **T9** | Map display | Software Integration | `NOT RUN (offline env missing deps)` | Static check confirms `SYNTHETIC GPS`, `MOCK MODE`, `REAL MODE`, `Policy Review Required` badges and Leaflet markers in `frontend/src/components/`. Live browser render `NOT RUN`. |
| **T10** | File access security | Software Integration | `PASS (unit/contract)` | `backend/tests/test_storage.py` & `cv_pipeline/tests/test_cropper.py` pass (path traversal & symlink escape rejected). Live HTTP `/api/media/crops/{id}` check `NOT RUN`. |
| **T11** | API contract compatibility | Software Integration | `PASS (unit/contract)` | `tests/contract/test_m0_m1_contracts.py` (9/9) and static `frontend/src/types/api.ts` enum parity check pass. Live sampled API response validation `NOT RUN`. |
| **T12** | Restart & retry behavior | Software Integration | `NOT RUN (offline env missing deps)` | `PROCESS_RESTARTED` error code is now present in `taxonomy.json`, `error_response.schema.json`, `openapi.yaml`, `api.ts`, and `test_lifecycle.py`. Live restart/retry tests in `test_api_m3.py` / `test_pipeline_integration.py` `NOT RUN`. |

---

## 5. Static Cross-Check Details

### `frontend/src/types/api.ts` vs `contracts/taxonomy.json`
- `WASTE_CLASSES` — **MATCH**
- `DETECTION_MODES` — **MATCH**
- `JOB_STATUSES` — **MATCH**
- `TASK_STATUSES` — **MATCH**
- `GPS_MATCH_STATUSES` — **MATCH**
- `TIMESTAMP_SOURCES` — **MATCH**
- `ERROR_CODES` — **MATCH** (includes `PROCESS_RESTARTED`)

### Provenance Badges in `frontend/src/components/`
- `Badges.tsx`: `SYNTHETIC GPS` / `Synthetic GPS`, `MOCK MODE`, `REAL MODE`, `Policy Review Required`
- `MapView.tsx`: `SYNTHETIC GPS`, `MOCK MODE` / `REAL MODE` marker popups & legend
- `TaskDrawer.tsx`: `Synthetic GPS Provenance`, `Mock Mode Output`, `Policy Review Required`
- `UploadForm.tsx`: `Synthetic GPS Notice`, `Mock Mode`, `Real Mode Limitation` / `Policy Review Required`

### Change Request Resolution
- **Closed:** `PROCESS_RESTARTED` added to `contracts/schemas/error_response.schema.json` and `contracts/openapi.yaml`. `@unittest.expectedFailure` removed from `tests/contract/test_m0_m1_contracts.py`.

---

## 6. Commands for Networked Final Verification (Pre-Sign-Off)

Run these in a networked environment to close the remaining `NOT RUN` items:

```bash
# 1. Backend API, persistence, restart & retry, and integration tests
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python3 -m pytest tests/ -v

# 2. Frontend typecheck & production build
cd ../frontend
npm install
npx tsc --noEmit && npm run build

# 3. Optional Real YOLO smoke test (T6) — document honest qualitative observations
cd ../backend
pip install ultralytics
python3 -c "from cv_pipeline import run_detection_pipeline; print('YOLO import ok')"
```
