# Synthetic Sample Test Fixture (Milestone M1)

> **Important Provenance Notice:**
> Both `sample_road.mp4` and `sample_gps.csv` in this directory are **100% synthetic test artifacts** generated programmatically by `generate_fixture.py`.
>
> They are intended solely for **Software Integration** and **Synthetic-Data Algorithm** tests (as defined in `docs/ACCEPTANCE_CRITERIA.md`). They do **NOT** prove:
> - Real-world GPS positioning accuracy (urban canyons, drift, camera-to-curb offset).
> - Real AI / YOLO detection quality on actual street footage.

## Files

| File | Description |
|---|---|
| `generate_fixture.py` | Deterministic generator script using OpenCV (`cv2`) and NumPy. |
| `sample_road.mp4` | 8-second, 640×360, 10 FPS (80 frames), `mp4v` synthetic road scene with scrolling lane markings, a `"SYNTHETIC TEST VIDEO"` banner, frame/PTS overlay, and colored placeholder boxes on detection frames. |
| `sample_gps.csv` | Companion 1 Hz synthetic UTC GPS track (`2026-12-25T08:00:00Z` to `2026-12-25T08:00:08Z`, 9 rows) along a short straight trajectory near Tokyo Station (`35.681236, 139.767125`). Every row has `is_synthetic=true`. |
| `expected_mock_result.json` | Deterministic expected `DetectionRunResult` conforming to `contracts/schemas/detection_result.schema.json` (`detection_mode="mock"`, `is_mock=true`, `model_name="mock-detector"`, `is_synthetic_gps=true`). |

## Mock Detections Included

| `frame_index` | `frame_pts_sec` | `frame_utc` | `waste_class` | `gps_match_status` |
|---:|---:|---|---|---|
| `10` | `1.0` | `2026-12-25T08:00:01Z` | `plastic_bottle` | `exact` |
| `35` | `3.5` | `2026-12-25T08:00:03.500Z` | `cardboard` | `interpolated` |
| `60` | `6.0` | `2026-12-25T08:00:06Z` | `plastic_bag` | `exact` |

## Regenerating

```bash
python3 tests/fixtures/synthetic_sample/generate_fixture.py
```

Requires `opencv-python` (`cv2`) and `numpy` to generate `sample_road.mp4`.
