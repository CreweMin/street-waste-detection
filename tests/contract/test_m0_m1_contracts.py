#!/usr/bin/env python3
"""Contract validation tests for Milestone M0 (contracts) and M1 (synthetic fixture).

Uses Python standard library only so it runs without pytest or jsonschema.
Uses cv2 optionally to inspect sample_road.mp4 properties if installed.
"""

from __future__ import annotations

import csv
import json
import math
import re
import unittest
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTRACTS_DIR = REPO_ROOT / "contracts"
SCHEMAS_DIR = CONTRACTS_DIR / "schemas"
TAXONOMY_PATH = CONTRACTS_DIR / "taxonomy.json"
FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures" / "synthetic_sample"
GPS_CSV_PATH = FIXTURE_DIR / "sample_gps.csv"
EXPECTED_MOCK_PATH = FIXTURE_DIR / "expected_mock_result.json"
VIDEO_PATH = FIXTURE_DIR / "sample_road.mp4"

CROP_KEY_RE = re.compile(r"^crops/[^/]+/[^/]+\.jpg$")


def parse_utc(value: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"Expected string timestamp, got {type(value).__name__}")
    if value.endswith("Z"):
        dt = datetime.fromisoformat(value[:-1] + "+00:00")
    else:
        dt = datetime.fromisoformat(value)
    if dt.tzinfo is None or dt.utcoffset() != timezone.utc.utcoffset(dt):
        raise ValueError(f"Timestamp is not UTC: {value}")
    return dt


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


class TestM0Contracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.taxonomy = json.loads(TAXONOMY_PATH.read_text(encoding="utf-8"))
        cls.schemas = {
            p.name: json.loads(p.read_text(encoding="utf-8"))
            for p in sorted(SCHEMAS_DIR.glob("*.json"))
        }

    def test_taxonomy_structure_and_transitions(self) -> None:
        required_keys = {
            "schema_version",
            "waste_classes",
            "detection_modes",
            "job_statuses",
            "job_transitions",
            "task_statuses",
            "task_transitions",
            "active_task_statuses_for_dedup",
            "gps_match_statuses",
            "timestamp_sources",
            "gps_sources",
            "video_start_sources",
            "error_codes",
        }
        self.assertTrue(required_keys.issubset(self.taxonomy.keys()))

        job_statuses = set(self.taxonomy["job_statuses"])
        for src, targets in self.taxonomy["job_transitions"].items():
            self.assertIn(src, job_statuses)
            self.assertTrue(set(targets).issubset(job_statuses))

        task_statuses = set(self.taxonomy["task_statuses"])
        for src, targets in self.taxonomy["task_transitions"].items():
            self.assertIn(src, task_statuses)
            self.assertTrue(set(targets).issubset(task_statuses))

        self.assertTrue(
            set(self.taxonomy["active_task_statuses_for_dedup"]).issubset(task_statuses)
        )

    def test_schema_files_present_and_well_formed(self) -> None:
        expected = {
            "detection_result.schema.json",
            "error_response.schema.json",
            "gps_track.schema.json",
        }
        self.assertTrue(expected.issubset(self.schemas.keys()))
        for name, schema in self.schemas.items():
            with self.subTest(schema=name):
                self.assertEqual(
                    schema.get("$schema"), "https://json-schema.org/draft/2020-12/schema"
                )
                self.assertIn("$id", schema)
                self.assertIn("title", schema)
                self.assertEqual(schema.get("type"), "object")
                self.assertIn("required", schema)
                self.assertIn("properties", schema)

    def test_detection_result_schema_matches_taxonomy(self) -> None:
        schema = self.schemas["detection_result.schema.json"]
        self.assertEqual(
            schema["properties"]["detection_mode"]["enum"],
            self.taxonomy["detection_modes"],
        )
        det_props = schema["$defs"]["DetectionItem"]["properties"]
        self.assertEqual(
            det_props["waste_class"]["enum"], self.taxonomy["waste_classes"]
        )
        self.assertEqual(
            det_props["gps_match_status"]["enum"], self.taxonomy["gps_match_statuses"]
        )
        self.assertEqual(
            det_props["timestamp_source"]["enum"], self.taxonomy["timestamp_sources"]
        )

    def test_gps_track_schema_matches_taxonomy(self) -> None:
        schema = self.schemas["gps_track.schema.json"]
        self.assertIn(
            schema["properties"]["gps_source"]["const"], self.taxonomy["gps_sources"]
        )
        self.assertIs(schema["properties"]["is_synthetic"]["const"], True)
        point_props = schema["$defs"]["GpsPoint"]["properties"]
        self.assertIs(point_props["is_synthetic"]["const"], True)

    def test_error_response_schema_matches_taxonomy(self) -> None:
        """Verify error_response.schema.json error codes match taxonomy.json
        (including PROCESS_RESTARTED, added after Change Request resolution).
        """
        schema = self.schemas["error_response.schema.json"]
        schema_codes = set(schema["properties"]["error"]["properties"]["code"]["enum"])
        taxonomy_codes = set(self.taxonomy["error_codes"])
        self.assertEqual(schema_codes, taxonomy_codes)

    def test_openapi_error_codes_match_taxonomy(self) -> None:
        """Verify contracts/openapi.yaml ErrorDetail code enum matches taxonomy.json."""
        openapi_path = CONTRACTS_DIR / "openapi.yaml"
        text = openapi_path.read_text(encoding="utf-8")
        match = re.search(
            r"^\s*code:\s*\n\s*type:\s*string\s*\n\s*enum:\s*\n((?:\s*-\s*[A-Z_]+\s*\n)+)",
            text,
            re.MULTILINE,
        )
        self.assertIsNotNone(match, "Could not locate ErrorDetail code enum in openapi.yaml")
        openapi_codes = set(re.findall(r"-\s*([A-Z_]+)", match.group(1)))
        taxonomy_codes = set(self.taxonomy["error_codes"])
        self.assertEqual(openapi_codes, taxonomy_codes)


class TestM1SyntheticFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.taxonomy = json.loads(TAXONOMY_PATH.read_text(encoding="utf-8"))
        cls.expected_mock = json.loads(EXPECTED_MOCK_PATH.read_text(encoding="utf-8"))
        with GPS_CSV_PATH.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            cls.csv_fieldnames = list(reader.fieldnames or [])
            cls.gps_rows = list(reader)

    def test_sample_gps_csv_structure_and_bounds(self) -> None:
        self.assertEqual(
            self.csv_fieldnames,
            ["timestamp_utc", "latitude", "longitude", "is_synthetic"],
        )
        self.assertGreaterEqual(len(self.gps_rows), 2)

        prev_ts = None
        for idx, row in enumerate(self.gps_rows):
            with self.subTest(row=idx):
                ts = parse_utc(row["timestamp_utc"])
                if prev_ts is not None:
                    self.assertGreater(ts, prev_ts)
                prev_ts = ts

                lat = float(row["latitude"])
                lon = float(row["longitude"])
                self.assertGreaterEqual(lat, -90.0)
                self.assertLessEqual(lat, 90.0)
                self.assertGreaterEqual(lon, -180.0)
                self.assertLessEqual(lon, 180.0)
                self.assertEqual(row["is_synthetic"], "true")

    def test_expected_mock_result_schema_and_provenance(self) -> None:
        data = self.expected_mock
        required_top = {
            "job_id",
            "detection_mode",
            "is_mock",
            "model_name",
            "model_version",
            "policy_review_required",
            "frames_sampled",
            "frames_unmatched_gps",
            "detections",
        }
        self.assertEqual(set(data.keys()), required_top)
        self.assertIsInstance(data["job_id"], str)
        self.assertGreater(len(data["job_id"]), 0)
        self.assertEqual(data["detection_mode"], "mock")
        self.assertIs(data["is_mock"], True)
        self.assertEqual(data["model_name"], "mock-detector")
        self.assertIsInstance(data["model_version"], str)
        self.assertGreater(len(data["model_version"]), 0)
        self.assertIsInstance(data["policy_review_required"], bool)
        self.assertIsInstance(data["frames_sampled"], int)
        self.assertGreaterEqual(data["frames_sampled"], 0)
        self.assertIsInstance(data["frames_unmatched_gps"], int)
        self.assertGreaterEqual(data["frames_unmatched_gps"], 0)
        self.assertIsInstance(data["detections"], list)
        self.assertGreaterEqual(len(data["detections"]), 1)

        required_det = {
            "frame_index",
            "frame_pts_sec",
            "timestamp_source",
            "frame_utc",
            "waste_class",
            "confidence",
            "bbox",
            "crop_storage_key",
            "latitude",
            "longitude",
            "gps_match_status",
            "is_synthetic_gps",
        }

        gps_parsed = [
            (parse_utc(r["timestamp_utc"]), float(r["latitude"]), float(r["longitude"]))
            for r in self.gps_rows
        ]
        gps_by_ts = {ts: (lat, lon) for ts, lat, lon in gps_parsed}

        for idx, det in enumerate(data["detections"]):
            with self.subTest(detection=idx):
                self.assertEqual(set(det.keys()), required_det)
                self.assertIsInstance(det["frame_index"], int)
                self.assertGreaterEqual(det["frame_index"], 0)
                self.assertIsInstance(det["frame_pts_sec"], (int, float))
                self.assertGreaterEqual(det["frame_pts_sec"], 0.0)
                self.assertIn(
                    det["timestamp_source"], self.taxonomy["timestamp_sources"]
                )
                det_ts = parse_utc(det["frame_utc"])
                self.assertIn(det["waste_class"], self.taxonomy["waste_classes"])
                self.assertIsInstance(det["confidence"], (int, float))
                self.assertGreaterEqual(det["confidence"], 0.0)
                self.assertLessEqual(det["confidence"], 1.0)

                bbox = det["bbox"]
                self.assertEqual(set(bbox.keys()), {"x1", "y1", "x2", "y2"})
                for k in ("x1", "y1", "x2", "y2"):
                    self.assertIsInstance(bbox[k], (int, float))
                    self.assertGreaterEqual(bbox[k], 0.0)
                self.assertLess(bbox["x1"], bbox["x2"])
                self.assertLess(bbox["y1"], bbox["y2"])

                self.assertRegex(det["crop_storage_key"], CROP_KEY_RE)
                self.assertIs(det["is_synthetic_gps"], True)
                self.assertIn(
                    det["gps_match_status"], self.taxonomy["gps_match_statuses"]
                )

                lat, lon = det["latitude"], det["longitude"]
                if det["gps_match_status"] == "unmatched":
                    self.assertIsNone(lat)
                    self.assertIsNone(lon)
                else:
                    self.assertIsInstance(lat, (int, float))
                    self.assertIsInstance(lon, (int, float))
                    self.assertGreaterEqual(lat, -90.0)
                    self.assertLessEqual(lat, 90.0)
                    self.assertGreaterEqual(lon, -180.0)
                    self.assertLessEqual(lon, 180.0)

                    if det["gps_match_status"] == "exact":
                        self.assertIn(det_ts, gps_by_ts)
                        exp_lat, exp_lon = gps_by_ts[det_ts]
                        self.assertLessEqual(
                            haversine_m(lat, lon, exp_lat, exp_lon), 0.5
                        )
                    elif det["gps_match_status"] == "interpolated":
                        before = [p for p in gps_parsed if p[0] < det_ts]
                        after = [p for p in gps_parsed if p[0] > det_ts]
                        self.assertTrue(before and after)
                        t0, lat0, lon0 = before[-1]
                        t1, lat1, lon1 = after[0]
                        frac = (det_ts - t0).total_seconds() / (t1 - t0).total_seconds()
                        exp_lat = lat0 + frac * (lat1 - lat0)
                        exp_lon = lon0 + frac * (lon1 - lon0)
                        self.assertLessEqual(
                            haversine_m(lat, lon, exp_lat, exp_lon), 0.5
                        )

    def test_sample_road_mp4_exists_and_readable(self) -> None:
        self.assertTrue(VIDEO_PATH.exists(), f"Missing {VIDEO_PATH}")
        self.assertGreater(VIDEO_PATH.stat().st_size, 1000)

        try:
            import cv2
        except ImportError:
            self.skipTest("cv2 not installed; skipped video decode check")

        cap = cv2.VideoCapture(str(VIDEO_PATH))
        try:
            self.assertTrue(cap.isOpened(), "cv2 could not open sample_road.mp4")
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            fps = cap.get(cv2.CAP_PROP_FPS)
            frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            self.assertEqual(width, 640)
            self.assertEqual(height, 360)
            self.assertAlmostEqual(fps, 10.0, places=1)
            self.assertEqual(frame_count, 80)

            ok, frame = cap.read()
            self.assertTrue(ok)
            self.assertEqual(frame.shape, (360, 640, 3))
        finally:
            cap.release()


if __name__ == "__main__":
    unittest.main(verbosity=2)
