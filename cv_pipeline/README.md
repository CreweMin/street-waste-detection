# `cv_pipeline` — Pure Python CV & UTC GPS Sync Module

Pure Python package implementing Milestone **M4**:
- **PTS-aware frame sampling** (`video_reader.py`) with explicit `fps_fallback`.
- **UTC GPS CSV parsing & linear interpolation** (`gps_sync.py`) with timeline overlap checks and Haversine distance.
- **Replaceable detector protocol** (`detector_base.py`) ensuring `mock` and `real` parity.
- **Deterministic mock detector** (`mock_detector.py`).
- **Pipeline orchestrator** (`pipeline.py`) returning contract-compliant `DetectionRunResult` DTOs.

## Architectural Invariants

1. **Zero database or web imports:** Never imports `fastapi`, `sqlalchemy`, or `sqlite3`. Never writes to SQLite.
2. **Honest GPS matching:** Unmatched frames always emit `latitude=None`, `longitude=None`, `gps_match_status="unmatched"`. Coordinates `(0.0, 0.0)` are never fabricated.
3. **Mock / real parity:** Both `MockDetector` and future `YoloDetector` (M5) implement `BaseDetector` and produce the exact same `DetectionRunResult` schema, differentiated strictly by provenance fields (`detection_mode`, `is_mock`, `model_name`, `model_version`, `policy_review_required`).
4. **Honest provenance:** Synthetic GPS records retain `is_synthetic=True` and `gps_source="synthetic_csv"`, and detections retain `is_synthetic_gps=True`.
5. **No hidden fallback:** When PTS timestamps are missing or non-monotonic, `video_reader` explicitly falls back to `frame_index / reported_fps` and sets `timestamp_source="fps_fallback"`.

## Usage

```python
from cv_pipeline import MockDetector, load_gps_csv, parse_utc_iso, run_pipeline

track = load_gps_csv("track.csv")
result = run_pipeline(
    job_id="2c6b7e91-1a2b-4c3d-8e9f-0a1b2c3d4e5f",
    video_path="sample.mp4",
    gps_track=track,
    video_start_utc=parse_utc_iso("2026-12-25T08:00:00Z"),
    detector=MockDetector(),
    gps_time_offset_sec=0.0,
    sample_interval_sec=1.0,
    confidence_threshold=0.35,
    max_gps_gap_sec=10.0,
)
payload = result.to_dict()  # Matches contracts/schemas/detection_result.schema.json
```

## Dependencies

- **M4 Core & `MockDetector`:** Python standard library only (Python 3.9+ compatible).
- **Optional real video decoding:** `opencv-python-headless` (`cv2`) imported lazily inside `sample_video_frames()`. When not installed, `frames_override` can be supplied for pure-Python execution and tests.
- **Planned for M5:** `YoloDetector` (`ultralytics`) and JPEG crop writing (`cropper.py`). The `crop_writer` hook in `run_pipeline()` reserves `crops/<job_id>/<detection_id>.jpg` keys cleanly.

## Running Tests

```bash
python3 -m unittest discover -s cv_pipeline/tests -v
```
