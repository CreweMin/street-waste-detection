# API Contract — Street Waste Detection (MVP)

**Status:** Finalized MVP REST Contract  
**Base URL:** `/api`  
**Content Type:** `application/json` (except multipart uploads and image responses)  
**Last Updated:** 2026-12-25

---

## 1. Standard Error Response Format

All `4xx` and `5xx` API errors return a uniform JSON envelope:

```json
{
  "error": {
    "code": "INVALID_GPS_CSV",
    "message": "GPS CSV is missing required column 'timestamp_utc'.",
    "details": {
      "missing_columns": ["timestamp_utc"]
    },
    "request_id": "req_8f9a2b3c"
  }
}
```

### Standard Error Codes
| HTTP | Code | Meaning |
|---|---|---|
| `400` | `INVALID_FILE_TYPE` | Only `.mp4` and `.csv` are accepted |
| `400` | `INVALID_GPS_CSV` | Malformed CSV, missing columns, invalid lat/lon, or non-UTC timestamp |
| `400` | `INVALID_PATH` | Path traversal or disallowed media key |
| `404` | `RESOURCE_NOT_FOUND` | Video, job, detection, task, or media file not found |
| `409` | `INVALID_JOB_STATE` | Retry attempted on a job that is not `FAILED` |
| `409` | `INVALID_TASK_TRANSITION` | Disallowed cleanup task status transition |
| `413` | `FILE_TOO_LARGE` | Upload exceeded configured MVP size limit |
| `422` | `MISSING_VIDEO_START_TIME` | No UTC start time in metadata or upload form |
| `422` | `GPS_TIMELINE_MISMATCH` | GPS UTC track has zero overlap with video timeline |
| `500` | `INTERNAL_ERROR` | Unexpected server error |

---

## 2. Endpoints

### 2.1 Health Check
`GET /api/health`

**Response `200 OK`:**
```json
{
  "status": "ok",
  "database": "sqlite",
  "storage_ready": true
}
```

---

### 2.2 Upload Video + Synthetic GPS CSV & Create Job
`POST /api/videos`  
**Content-Type:** `multipart/form-data`

**Form Fields:**
| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| `video` | file (`.mp4`) | YES | — | Public road-scene MP4 video |
| `gps_csv` | file (`.csv`) | YES | — | Synthetic GPS CSV (`timestamp_utc,latitude,longitude`) |
| `video_start_utc` | string (ISO 8601 UTC) | Conditional | container metadata | Required if MP4 metadata lacks UTC start time |
| `detection_mode` | `"mock" \| "real"` | NO | `"mock"` | Detection execution mode |
| `gps_time_offset_sec` | float | NO | `0.0` | Configurable UTC alignment offset (seconds) |
| `sample_interval_sec` | float | NO | `1.0` | Frame sampling interval (must be `> 0`) |
| `confidence_threshold` | float | NO | `0.35` | Detection confidence cutoff (`0.0`–`1.0`) |

**Response `202 Accepted`:**
```json
{
  "video_id": "a1b2c3d4-0000-4000-8000-000000000001",
  "job_id": "2c6b7e91-1a2b-4c3d-8e9f-0a1b2c3d4e5f",
  "status": "QUEUED",
  "detection_mode": "mock",
  "is_mock": true,
  "gps_source": "synthetic_csv",
  "is_synthetic_gps": true,
  "gps_time_offset_sec": 0.0,
  "video_start_utc": "2026-12-25T08:00:00Z"
}
```

---

### 2.3 List Videos
`GET /api/videos`

**Response `200 OK`:**
```json
{
  "items": [
    {
      "id": "a1b2c3d4-0000-4000-8000-000000000001",
      "original_filename": "road_sample.mp4",
      "duration_sec": 30.5,
      "video_start_utc": "2026-12-25T08:00:00Z",
      "gps_source": "synthetic_csv",
      "is_synthetic_gps": true,
      "gps_point_count": 31,
      "created_at": "2026-12-25T08:10:00Z"
    }
  ]
}
```

---

### 2.4 List Jobs
`GET /api/jobs`

Optional query param: `status=QUEUED|PROCESSING|COMPLETED|FAILED`

**Response `200 OK`:**
```json
{
  "items": [
    {
      "id": "2c6b7e91-1a2b-4c3d-8e9f-0a1b2c3d4e5f",
      "video_id": "a1b2c3d4-0000-4000-8000-000000000001",
      "status": "COMPLETED",
      "detection_mode": "mock",
      "is_mock": true,
      "model_name": "mock-detector",
      "model_version": "1.0.0",
      "attempt_count": 1,
      "frames_sampled": 30,
      "frames_unmatched_gps": 0,
      "detections_found": 3,
      "error_code": null,
      "error_message": null,
      "created_at": "2026-12-25T08:10:00Z",
      "started_at": "2026-12-25T08:10:01Z",
      "completed_at": "2026-12-25T08:10:03Z"
    }
  ]
}
```

---

### 2.5 Get Job Detail
`GET /api/jobs/{job_id}`  
Returns a single job object with the same fields as above (plus `gps_time_offset_sec`, `sample_interval_sec`, `confidence_threshold`, `dedup_radius_meters`).

---

### 2.6 Retry Failed Job
`POST /api/jobs/{job_id}/retry`

**Response `202 Accepted`:**
```json
{
  "id": "2c6b7e91-1a2b-4c3d-8e9f-0a1b2c3d4e5f",
  "status": "QUEUED",
  "attempt_count": 1,
  "message": "Job re-queued for safe reprocessing."
}
```
Returns `409 INVALID_JOB_STATE` if the job is not currently `FAILED`.

---

### 2.7 List Frame Detections
`GET /api/detections`

Optional query params: `job_id`, `task_id`, `waste_class`, `detection_mode`

**Response `200 OK`:**
```json
{
  "items": [
    {
      "id": "9f8e7d6c-0000-4000-8000-000000000099",
      "job_id": "2c6b7e91-1a2b-4c3d-8e9f-0a1b2c3d4e5f",
      "cleanup_task_id": "77777777-0000-4000-8000-000000000001",
      "frame_index": 5,
      "frame_pts_sec": 5.012,
      "timestamp_source": "pts",
      "frame_utc": "2026-12-25T08:00:05.012000Z",
      "waste_class": "plastic_bottle",
      "confidence": 0.91,
      "bbox": { "x1": 420.0, "y1": 510.0, "x2": 475.0, "y2": 605.0 },
      "evidence_image_url": "/api/media/crops/9f8e7d6c-0000-4000-8000-000000000099",
      "latitude": 35.681236,
      "longitude": 139.767125,
      "gps_match_status": "interpolated",
      "is_synthetic_gps": true,
      "detection_mode": "mock",
      "is_mock": true,
      "model_name": "mock-detector",
      "model_version": "1.0.0",
      "policy_review_required": true
    }
  ]
}
```

---

### 2.8 List Cleanup Tasks (for Map & List Views)
`GET /api/tasks`

Optional query params:
- `status=OPEN|IN_PROGRESS|RESOLVED|DISMISSED`
- `waste_class=plastic_bottle|cardboard|plastic_bag|other_litter`
- `detection_mode=mock|real`
- `bbox=min_lon,min_lat,max_lon,max_lat`

**Response `200 OK`:**
```json
{
  "items": [
    {
      "id": "77777777-0000-4000-8000-000000000001",
      "primary_class": "plastic_bottle",
      "status": "OPEN",
      "latitude": 35.681236,
      "longitude": 139.767125,
      "is_synthetic_gps": true,
      "detection_mode": "mock",
      "is_mock": true,
      "detection_count": 2,
      "representative_detection_id": "9f8e7d6c-0000-4000-8000-000000000099",
      "evidence_image_url": "/api/media/crops/9f8e7d6c-0000-4000-8000-000000000099",
      "notes": null,
      "first_seen_utc": "2026-12-25T08:00:05.012000Z",
      "last_seen_utc": "2026-12-25T08:00:06.004000Z",
      "updated_at": "2026-12-25T08:10:03Z"
    }
  ]
}
```

---

### 2.9 Get Cleanup Task Detail
`GET /api/tasks/{task_id}`  
Returns the task object plus its linked `detections[]` array for the detail drawer.

---

### 2.10 Update Cleanup Task Status / Notes
`PATCH /api/tasks/{task_id}`

**Request:**
```json
{
  "status": "RESOLVED",
  "notes": "Cleared during MVP review test."
}
```

**Response `200 OK`:**
Returns the updated task object.

---

### 2.11 Serve Detection Evidence Crop (Controlled Access)
`GET /api/media/crops/{detection_id}`

- Looks up `crop_storage_key` in SQLite by `detection_id`.
- Validates that the resolved path is strictly inside `DATA_MEDIA_ROOT/crops/`.
- Returns `image/jpeg` (`200 OK`) or standard `404 RESOURCE_NOT_FOUND` / `400 INVALID_PATH`.
- Never accepts arbitrary filenames or directory paths from the client.
