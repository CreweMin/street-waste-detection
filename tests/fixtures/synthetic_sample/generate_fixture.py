#!/usr/bin/env python3
"""Deterministic synthetic test fixture generator for Milestone M1.

Generates:
  - sample_road.mp4: 8-second, 640x360, 10 FPS synthetic road scene video.
  - sample_gps.csv: Companion 1 Hz synthetic UTC GPS track near Tokyo Station.
  - expected_mock_result.json: Deterministic DetectionRunResult matching
    contracts/schemas/detection_result.schema.json.

All generated outputs are SYNTHETIC test artifacts. They do NOT prove
real-world GPS accuracy or real AI detection quality.
"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

FIXTURE_DIR = Path(__file__).resolve().parent
VIDEO_PATH = FIXTURE_DIR / "sample_road.mp4"
GPS_CSV_PATH = FIXTURE_DIR / "sample_gps.csv"
EXPECTED_JSON_PATH = FIXTURE_DIR / "expected_mock_result.json"

WIDTH = 640
HEIGHT = 360
FPS = 10
DURATION_SEC = 8
TOTAL_FRAMES = FPS * DURATION_SEC  # 80 frames

START_UTC = datetime(2026, 12, 25, 8, 0, 0, tzinfo=timezone.utc)
START_LAT = 35.681236  # Tokyo Station area (synthetic trajectory)
START_LON = 139.767125
DELTA_LAT_PER_SEC = 0.000080
DELTA_LON_PER_SEC = 0.000040

JOB_ID = "mock-job-synthetic-sample-001"

# Deterministic mock detections aligned to synthetic video frames and GPS track.
SYNTHETIC_DETECTIONS = [
    {
        "det_id": "det_0001",
        "frame_index": 10,
        "frame_pts_sec": 1.0,
        "waste_class": "plastic_bottle",
        "confidence": 0.92,
        "bbox": {"x1": 240.0, "y1": 220.0, "x2": 290.0, "y2": 280.0},
        "color_bgr": (235, 160, 40),
        "gps_match_status": "exact",
    },
    {
        "det_id": "det_0002",
        "frame_index": 35,
        "frame_pts_sec": 3.5,
        "waste_class": "cardboard",
        "confidence": 0.87,
        "bbox": {"x1": 310.0, "y1": 205.0, "x2": 410.0, "y2": 295.0},
        "color_bgr": (70, 140, 200),
        "gps_match_status": "interpolated",
    },
    {
        "det_id": "det_0003",
        "frame_index": 60,
        "frame_pts_sec": 6.0,
        "waste_class": "plastic_bag",
        "confidence": 0.81,
        "bbox": {"x1": 180.0, "y1": 230.0, "x2": 250.0, "y2": 290.0},
        "color_bgr": (220, 220, 235),
        "gps_match_status": "exact",
    },
]


def format_utc(dt: datetime) -> str:
    if dt.microsecond == 0:
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def gps_coords_at(offset_sec: float) -> tuple[float, float]:
    lat = round(START_LAT + DELTA_LAT_PER_SEC * offset_sec, 6)
    lon = round(START_LON + DELTA_LON_PER_SEC * offset_sec, 6)
    return lat, lon


def write_gps_csv() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for sec in range(DURATION_SEC + 1):  # 0..8 inclusive (9 points)
        ts = START_UTC + timedelta(seconds=sec)
        lat, lon = gps_coords_at(float(sec))
        rows.append(
            {
                "timestamp_utc": format_utc(ts),
                "latitude": f"{lat:.6f}",
                "longitude": f"{lon:.6f}",
                "is_synthetic": "true",
            }
        )

    with GPS_CSV_PATH.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(
            fh, fieldnames=["timestamp_utc", "latitude", "longitude", "is_synthetic"]
        )
        writer.writeheader()
        writer.writerows(rows)

    print(f"Wrote {GPS_CSV_PATH} ({len(rows)} rows)")
    return rows


def write_expected_mock_result() -> dict:
    detections = []
    for item in SYNTHETIC_DETECTIONS:
        pts_sec = item["frame_pts_sec"]
        frame_utc = format_utc(START_UTC + timedelta(seconds=pts_sec))
        lat, lon = gps_coords_at(pts_sec)
        detections.append(
            {
                "frame_index": item["frame_index"],
                "frame_pts_sec": pts_sec,
                "timestamp_source": "pts",
                "frame_utc": frame_utc,
                "waste_class": item["waste_class"],
                "confidence": item["confidence"],
                "bbox": item["bbox"],
                "crop_storage_key": f"crops/{JOB_ID}/{item['det_id']}.jpg",
                "latitude": lat,
                "longitude": lon,
                "gps_match_status": item["gps_match_status"],
                "is_synthetic_gps": True,
            }
        )

    payload = {
        "job_id": JOB_ID,
        "detection_mode": "mock",
        "is_mock": True,
        "model_name": "mock-detector",
        "model_version": "1.0.0",
        "policy_review_required": False,
        "frames_sampled": DURATION_SEC,
        "frames_unmatched_gps": 0,
        "detections": detections,
    }

    with EXPECTED_JSON_PATH.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
        fh.write("\n")

    print(f"Wrote {EXPECTED_JSON_PATH} ({len(detections)} detections)")
    return payload


def write_synthetic_video() -> bool:
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        print(
            f"SKIPPED video generation: missing dependency ({exc}). "
            "Install opencv-python and numpy, or generate with ffmpeg.",
            file=sys.stderr,
        )
        return False

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(VIDEO_PATH), fourcc, float(FPS), (WIDTH, HEIGHT))
    if not writer.isOpened():
        print(f"ERROR: Could not open VideoWriter for {VIDEO_PATH}", file=sys.stderr)
        return False

    det_by_frame = {d["frame_index"]: d for d in SYNTHETIC_DETECTIONS}

    try:
        for frame_idx in range(TOTAL_FRAMES):
            pts_sec = frame_idx / float(FPS)
            frame = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)

            # Sky / horizon background
            frame[:140, :] = (230, 200, 165)
            # Sidewalk / curb band
            frame[140:175, :] = (165, 165, 170)
            # Asphalt road
            frame[175:, :] = (75, 75, 80)

            # Scrolling dashed lane markings to make playback visibly dynamic
            dash_offset = (frame_idx * 12) % 80
            for x in range(-80, WIDTH + 80, 80):
                x0 = x - dash_offset
                cv2.rectangle(frame, (x0, 255), (x0 + 42, 263), (225, 225, 225), -1)

            # Curb line
            cv2.line(frame, (0, 175), (WIDTH, 175), (210, 210, 215), 2)

            # Draw synthetic placeholder object on frames referenced in expected_mock_result.json
            det = det_by_frame.get(frame_idx)
            if det is not None:
                b = det["bbox"]
                p1 = (int(b["x1"]), int(b["y1"]))
                p2 = (int(b["x2"]), int(b["y2"]))
                cv2.rectangle(frame, p1, p2, det["color_bgr"], -1)
                cv2.rectangle(frame, p1, p2, (255, 255, 255), 2)
                cv2.putText(
                    frame,
                    det["waste_class"],
                    (p1[0], max(15, p1[1] - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.45,
                    (255, 255, 255),
                    1,
                    cv2.LINE_AA,
                )

            # Top banner clearly marking the fixture as synthetic
            cv2.rectangle(frame, (0, 0), (WIDTH, 32), (35, 35, 140), -1)
            cv2.putText(
                frame,
                "SYNTHETIC TEST VIDEO - NOT REAL FOOTAGE",
                (12, 22),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                1,
                cv2.LINE_AA,
            )

            # Bottom telemetry overlay (frame index, PTS, synthetic UTC)
            ts_str = format_utc(START_UTC + timedelta(seconds=pts_sec))
            cv2.putText(
                frame,
                f"frame={frame_idx:03d}  pts={pts_sec:04.1f}s  utc={ts_str}  [SYNTHETIC GPS]",
                (12, HEIGHT - 12),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                (240, 240, 120),
                1,
                cv2.LINE_AA,
            )

            writer.write(frame)
    finally:
        writer.release()

    print(f"Wrote {VIDEO_PATH} ({TOTAL_FRAMES} frames, {FPS} FPS, {WIDTH}x{HEIGHT})")
    return True


def main() -> int:
    write_gps_csv()
    write_expected_mock_result()
    video_ok = write_synthetic_video()
    return 0 if video_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
