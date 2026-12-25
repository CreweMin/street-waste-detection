# Acceptance Criteria & Test Strategy — Street Waste Detection (MVP)

**Status:** Finalized MVP Verification Baseline  
**Last Updated:** 2026-12-25

---

## 1. Critical Evaluation Distinction

To avoid misleading stakeholders, all test results and reports must strictly separate four categories:

| Category | What It Proves | What It Does **NOT** Prove |
|---|---|---|
| **1. Software Integration Correctness** | APIs, SQLite persistence, job states, retry logic, security checks, and UI flows work reliably together. | Does not prove GPS or AI accuracy. |
| **2. Synthetic-Data Algorithm Accuracy** | PTS math, UTC alignment, offset handling, and linear interpolation compute the right values on controlled synthetic CSVs. | **Does not prove real-world GPS positioning accuracy.** |
| **3. Real-World GPS Accuracy** | Real field GPS accuracy under urban canyons, drift, and camera-to-curb offsets. | **Out of scope for MVP** (MVP uses synthetic CSVs only). |
| **4. Real Model Detection Quality** | How well pretrained YOLO detects real discarded litter on actual street footage while excluding bins/pedestrians/shops. | Must be reported honestly with limitations; never inflated by `mock` results. |

> **Hard Rule:** Synthetic test passes and `mock` mode runs must **never** be cited as proof of real-world GPS accuracy or real AI detection quality.

---

## 2. MVP Test Matrix

| # | Test Area | Verification Category | Concrete Test Case & Pass Criteria |
|---|---|---|---|
| **T1** | Video upload & validation | Software Integration | Valid `.mp4` returns `202 Accepted` and stores file with UUID filename; invalid extension returns `400 INVALID_FILE_TYPE`; oversized file returns `413 FILE_TOO_LARGE` with 0 orphan DB rows. |
| **T2** | GPS CSV validation | Software Integration | Missing columns (`timestamp_utc`, `latitude`, `longitude`), out-of-range coords (`lat > 90`), or non-UTC timestamps return `400 INVALID_GPS_CSV` with 0 orphan DB rows. |
| **T3** | UTC timestamp alignment | Synthetic Algorithm | Given `video_start_utc`, frame PTS, and `gps_time_offset_sec` (test both `0.0` and `+5.0`/`-5.0`), computed `frame_utc` matches exact expected UTC timestamp; zero-overlap CSV returns `422 GPS_TIMELINE_MISMATCH`. |
| **T4** | Synthetic GPS interpolation | Synthetic Algorithm | On known ground-truth synthetic UTC track, interpolated coordinates match expected values within `<= 0.5m` (Haversine); frames outside track or inside gap `> max_gps_gap_sec` are marked `unmatched` with `NULL` coords (never `(0,0)`). |
| **T5** | Mock detection | Software Integration | Running `detection_mode="mock"` produces deterministic expected classes/boxes/confidences with `is_mock=true`, `model_name="mock-detector"`, and matching UI **Mock** badge. |
| **T6** | Real model inference | Real Model Quality *(Smoke)* | Running `detection_mode="real"` invokes YOLO via `BaseDetector`, records real `model_name`/`model_version`, sets `is_mock=false`, outputs only valid schema classes, and sets `policy_review_required=true`. Baseline accuracy limitations are documented in the QA report. |
| **T7** | Database persistence | Software Integration | Videos, GPS points, jobs, detections, and cleanup tasks persist in SQLite across server stop/start with intact foreign keys and `is_synthetic_gps=true`. |
| **T8** | Cleanup task lifecycle | Software Integration | Creating task (`OPEN`), updating (`OPEN` → `IN_PROGRESS` → `RESOLVED` or `DISMISSED`), invalid transition returning `409`, and persisting notes across reload all pass. Repeated same-class detections within `10m` attach to active `OPEN`/`IN_PROGRESS` task; detections after `RESOLVED` create a new task. |
| **T9** | Map display | Software Integration | Leaflet renders tasks at expected coordinates, colors markers by status, displays visible **Synthetic GPS** and **Mock/Real** labels, and opens detail drawer with valid cropped image (`HTTP 200`). |
| **T10** | File access security | Software Integration | Requests attempting path traversal (`../`), arbitrary filenames, or missing detection IDs on `/api/media/crops/{id}` return `400`/`404` and never expose files outside `DATA_MEDIA_ROOT/crops/`. |
| **T11** | API contract compatibility | Software Integration | 100% of sampled API responses and CV module outputs validate against `contracts/openapi.yaml` and `contracts/schemas/*.json`. |
| **T12** | Restart & retry behavior | Software Integration | Simulating process restart with a job in `PROCESSING` transitions it to `FAILED` (`error_code="PROCESS_RESTARTED"`) on startup. Calling `POST /api/jobs/{id}/retry` clears stale partial detections/crops, re-queues job, completes cleanly without duplicates, and rejects retry on `COMPLETED` jobs with `409`. |

---

## 3. MVP Sign-Off Conditions

The MVP is accepted when:
1. All **Software Integration** tests (`T1, T2, T5, T7, T8, T9, T10, T11, T12`) pass 100%.
2. All **Synthetic-Data Algorithm** tests (`T3, T4`) pass with documented error bounds.
3. **Real Model** smoke test (`T6`) runs end-to-end successfully and produces an honest limitations note (no overstated accuracy claim).
4. **Synthetic GPS** and **Mock Mode** indicators are clearly visible wherever results are displayed.
5. Clean setup and run steps work reproducibly from `README.md` with zero undocumented manual steps.
