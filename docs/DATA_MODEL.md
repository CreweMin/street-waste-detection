# Data Model — Street Waste Detection (MVP)

**Status:** Finalized MVP Schema Contract  
**Database Engine:** SQLite (via SQLAlchemy 2.0)  
**Last Updated:** 2026-12-25

---

## 1. Entity Relationship Overview

```text
videos (1) ──── (N) gps_points
   │
   │ (1)
   ▼ (N)
upload_jobs (1) ──── (N) frame_detections (N) ──── (0..1) cleanup_tasks
```

- Every `frame_detection` belongs to one `upload_job` and one `video`.
- Every `frame_detection` optionally links to one `cleanup_task` (many detections can provide evidence for one candidate cleanup task).
- Deleting/retrying a failed `upload_job` removes only that job's stale `frame_detections` and unreferenced crop files.

---

## 2. Canonical Enumerations

### 2.1 `WasteClass`
- `plastic_bottle`
- `cardboard`
- `plastic_bag`
- `other_litter`

### 2.2 `DetectionMode`
- `mock`
- `real`

### 2.3 `JobStatus`
- `QUEUED`
- `PROCESSING`
- `COMPLETED`
- `FAILED`

### 2.4 `TaskStatus`
- `OPEN`
- `IN_PROGRESS`
- `RESOLVED`
- `DISMISSED`

### 2.5 `GpsMatchStatus`
- `exact` — matched exact GPS timestamp
- `interpolated` — linearly interpolated between adjacent GPS points within max gap
- `unmatched` — outside GPS timeline or gap exceeded threshold

### 2.6 `TimestampSource`
- `pts` — actual MP4 presentation timestamp
- `fps_fallback` — calculated via `frame_index / fps` (explicit fallback)

---

## 3. Table Schemas

### 3.1 `videos` (Video Metadata)

| Column | Type | Nullable | Default | Description |
|---|---|---|---|---|
| `id` | TEXT (UUID) | NO | generated | Primary key |
| `original_filename` | TEXT | NO | — | Sanitized display name from upload |
| `storage_key` | TEXT | NO | — | Relative path under media root (`videos/<id>.mp4`) |
| `gps_storage_key` | TEXT | NO | — | Relative path under media root (`gps/<id>.csv`) |
| `content_type` | TEXT | NO | — | Validated MIME type (`video/mp4`) |
| `file_size_bytes` | INTEGER | NO | — | Video file size |
| `duration_sec` | REAL | YES | NULL | Parsed video duration |
| `width_px` | INTEGER | YES | NULL | Frame width |
| `height_px` | INTEGER | YES | NULL | Frame height |
| `reported_fps` | REAL | YES | NULL | Container-reported FPS |
| `video_start_utc` | TEXT (ISO 8601 UTC) | NO | — | Anchor UTC start time of video frame 0 |
| `video_start_source` | TEXT | NO | — | `"user_supplied"` or `"container_metadata"` |
| `gps_source` | TEXT | NO | `"synthetic_csv"` | Explicit provenance label |
| `is_synthetic_gps` | BOOLEAN | NO | `true` | Always `true` for MVP synthetic CSVs |
| `created_at` | TEXT (ISO 8601 UTC) | NO | now() | Record creation time |

### 3.2 `gps_points` (GPS Track)

| Column | Type | Nullable | Default | Description |
|---|---|---|---|---|
| `id` | INTEGER | NO | autoincrement | Primary key |
| `video_id` | TEXT (UUID) | NO | — | FK -> `videos.id` |
| `seq_index` | INTEGER | NO | — | Chronological order index |
| `timestamp_utc` | TEXT (ISO 8601 UTC) | NO | — | Point timestamp in UTC |
| `latitude` | REAL | NO | — | Range `-90.0` to `90.0` |
| `longitude` | REAL | NO | — | Range `-180.0` to `180.0` |
| `is_synthetic` | BOOLEAN | NO | `true` | Never represented as real GPS |

**Index:** `(video_id, timestamp_utc)`  
**CSV Input Contract:** Required header columns: `timestamp_utc,latitude,longitude` (optional: `is_synthetic` which defaults to `true` and must be labeled synthetic in MVP).

### 3.3 `upload_jobs` (Upload & Processing Job)

| Column | Type | Nullable | Default | Description |
|---|---|---|---|---|
| `id` | TEXT (UUID) | NO | generated | Primary key |
| `video_id` | TEXT (UUID) | NO | — | FK -> `videos.id` |
| `status` | TEXT | NO | `"QUEUED"` | `QUEUED`, `PROCESSING`, `COMPLETED`, `FAILED` |
| `detection_mode` | TEXT | NO | `"mock"` | `mock` or `real` |
| `gps_time_offset_sec` | REAL | NO | `0.0` | Configurable UTC alignment offset |
| `sample_interval_sec` | REAL | NO | `1.0` | Frame sampling interval |
| `confidence_threshold` | REAL | NO | `0.35` | Detection confidence cutoff |
| `dedup_radius_meters` | REAL | NO | `10.0` | Best-effort candidate task radius |
| `model_name` | TEXT | YES | NULL | Set when executed (e.g., `mock-detector`, `yolov8n`) |
| `model_version` | TEXT | YES | NULL | Set when executed (e.g., `1.0.0`) |
| `is_mock` | BOOLEAN | NO | `false` | `true` when `detection_mode == "mock"` |
| `attempt_count` | INTEGER | NO | `0` | Incremented on each execution start |
| `frames_sampled` | INTEGER | NO | `0` | Count of frames processed |
| `frames_unmatched_gps` | INTEGER | NO | `0` | Count of frames without valid GPS match |
| `detections_found` | INTEGER | NO | `0` | Count of persisted detections |
| `error_code` | TEXT | YES | NULL | Machine-readable failure code |
| `error_message` | TEXT | YES | NULL | Human-readable failure reason |
| `created_at` | TEXT (ISO 8601 UTC) | NO | now() | Job creation time |
| `started_at` | TEXT (ISO 8601 UTC) | YES | NULL | Latest attempt start time |
| `completed_at` | TEXT (ISO 8601 UTC) | YES | NULL | Completion or failure time |
| `updated_at` | TEXT (ISO 8601 UTC) | NO | now() | Last state update |

#### Job Lifecycle Transitions
```text
             ┌──────────────────────────────┐
             ▼                              │
[QUEUED] ──► [PROCESSING] ──► [COMPLETED]   │ (POST /api/jobs/{id}/retry)
                │                           │
                └──────────► [FAILED] ──────┘
```
- `PROCESSING` → `COMPLETED` (normal success).
- `PROCESSING` → `FAILED` (validation/runtime error or startup recovery with `PROCESS_RESTARTED`).
- `FAILED` → `QUEUED` (only via explicit retry endpoint).
- Invalid transitions (e.g., retrying `COMPLETED` or `PROCESSING`) must return HTTP `409 Conflict`.

### 3.4 `frame_detections` (Frame Detection)

| Column | Type | Nullable | Default | Description |
|---|---|---|---|---|
| `id` | TEXT (UUID) | NO | generated | Primary key |
| `job_id` | TEXT (UUID) | NO | — | FK -> `upload_jobs.id` |
| `video_id` | TEXT (UUID) | NO | — | FK -> `videos.id` |
| `cleanup_task_id` | TEXT (UUID) | YES | NULL | FK -> `cleanup_tasks.id` |
| `frame_index` | INTEGER | NO | — | Zero-based frame index |
| `frame_pts_sec` | REAL | NO | — | Elapsed seconds from video start |
| `timestamp_source` | TEXT | NO | — | `pts` or `fps_fallback` |
| `frame_utc` | TEXT (ISO 8601 UTC) | NO | — | `video_start_utc + frame_pts_sec + offset` |
| `waste_class` | TEXT | NO | — | Canonical `WasteClass` enum |
| `confidence` | REAL | NO | — | Range `0.0` to `1.0` |
| `bbox_x1` | REAL | NO | — | Top-left X (pixels) |
| `bbox_y1` | REAL | NO | — | Top-left Y (pixels) |
| `bbox_x2` | REAL | NO | — | Bottom-right X (pixels) |
| `bbox_y2` | REAL | NO | — | Bottom-right Y (pixels) |
| `crop_storage_key` | TEXT | NO | — | Relative path (`crops/<job_id>/<id>.jpg`) |
| `latitude` | REAL | YES | NULL | Interpolated GPS latitude (NULL if unmatched) |
| `longitude` | REAL | YES | NULL | Interpolated GPS longitude (NULL if unmatched) |
| `gps_match_status` | TEXT | NO | — | `exact`, `interpolated`, `unmatched` |
| `is_synthetic_gps` | BOOLEAN | NO | `true` | Inherited from video GPS provenance |
| `detection_mode` | TEXT | NO | — | `mock` or `real` |
| `is_mock` | BOOLEAN | NO | — | `true` iff `detection_mode == "mock"` |
| `model_name` | TEXT | NO | — | Model identifier |
| `model_version` | TEXT | NO | — | Model version string |
| `policy_review_required` | BOOLEAN | NO | `true` | Flags baseline litter policy caveat |
| `created_at` | TEXT (ISO 8601 UTC) | NO | now() | Record creation time |

### 3.5 `cleanup_tasks` (Cleanup Task)

| Column | Type | Nullable | Default | Description |
|---|---|---|---|---|
| `id` | TEXT (UUID) | NO | generated | Primary key |
| `primary_class` | TEXT | NO | — | Canonical `WasteClass` enum |
| `status` | TEXT | NO | `"OPEN"` | `OPEN`, `IN_PROGRESS`, `RESOLVED`, `DISMISSED` |
| `latitude` | REAL | NO | — | Representative latitude |
| `longitude` | REAL | NO | — | Representative longitude |
| `is_synthetic_gps` | BOOLEAN | NO | `true` | Provenance warning flag |
| `is_mock` | BOOLEAN | NO | — | Provenance warning flag |
| `detection_mode` | TEXT | NO | — | `mock` or `real` |
| `detection_count` | INTEGER | NO | `1` | Linked detection evidence count |
| `representative_detection_id` | TEXT (UUID) | YES | NULL | Best-confidence linked detection ID |
| `notes` | TEXT | YES | NULL | Operator notes (e.g., dismissal reason) |
| `first_seen_utc` | TEXT (ISO 8601 UTC) | NO | — | Earliest linked detection timestamp |
| `last_seen_utc` | TEXT (ISO 8601 UTC) | NO | — | Latest linked detection timestamp |
| `created_at` | TEXT (ISO 8601 UTC) | NO | now() | Task creation time |
| `updated_at` | TEXT (ISO 8601 UTC) | NO | now() | Last status/note update |

#### Cleanup Task Lifecycle Transitions
```text
[OPEN] ──► [IN_PROGRESS] ──► [RESOLVED]
   │             │
   ├──► [RESOLVED] (direct completion allowed in MVP)
   └──► [DISMISSED] ◄────────┘ (false positive, out-of-policy, or duplicate)
```
- **Allowed transitions:**
  - `OPEN` → `IN_PROGRESS`, `RESOLVED`, `DISMISSED`
  - `IN_PROGRESS` → `RESOLVED`, `DISMISSED`, `OPEN`
  - `RESOLVED` → `OPEN` (re-open if needed manually)
  - `DISMISSED` → `OPEN` (undo accidental dismissal)
- Auto-grouping attaches new detections **only** to `OPEN` or `IN_PROGRESS` tasks.

---

## 4. CV Module Output Contract (Mock & Real Parity)

The CV pipeline returns a single structured payload (`DetectionRunResult`) to the backend—**never** writing to SQLite directly:

```json
{
  "job_id": "2c6b7e91-1a2b-4c3d-8e9f-0a1b2c3d4e5f",
  "detection_mode": "mock",
  "is_mock": true,
  "model_name": "mock-detector",
  "model_version": "1.0.0",
  "policy_review_required": true,
  "frames_sampled": 30,
  "frames_unmatched_gps": 0,
  "detections": [
    {
      "frame_index": 5,
      "frame_pts_sec": 5.012,
      "timestamp_source": "pts",
      "frame_utc": "2026-12-25T08:00:05.012000Z",
      "waste_class": "plastic_bottle",
      "confidence": 0.91,
      "bbox": { "x1": 420.0, "y1": 510.0, "x2": 475.0, "y2": 605.0 },
      "crop_storage_key": "crops/2c6b7e91-1a2b-4c3d-8e9f-0a1b2c3d4e5f/9f8e7d6c.jpg",
      "latitude": 35.681236,
      "longitude": 139.767125,
      "gps_match_status": "interpolated",
      "is_synthetic_gps": true
    }
  ]
}
```
For `real` mode, the exact same JSON structure is returned with `"detection_mode": "real"`, `"is_mock": false`, `"model_name": "yolov8n"`, and the actual model version.
