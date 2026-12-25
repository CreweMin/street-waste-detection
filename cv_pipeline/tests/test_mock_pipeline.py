"""Tests for T5 (deterministic MockDetector, schema parity, and forbidden imports)."""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

from cv_pipeline import (
    BaseDetector,
    MockDetector,
    RawFrame,
    parse_gps_csv_text,
    parse_utc_iso,
    run_pipeline,
)
from cv_pipeline.models import (
    GPS_MATCH_STATUSES,
    TIMESTAMP_SOURCES,
    WASTE_CLASSES,
)

CROP_KEY_RE = re.compile(r"^crops/[^/]+/[^/]+\.jpg$")
FORBIDDEN_IMPORTS = {"fastapi", "sqlalchemy", "sqlite3"}


class TestT5MockPipelineAndContracts(unittest.TestCase):
    def _make_fixtures(self):
        track = parse_gps_csv_text(
            "timestamp_utc,latitude,longitude\n"
            "2026-12-25T08:00:00Z,35.681200,139.767100\n"
            "2026-12-25T08:00:05Z,35.681300,139.767200\n"
            "2026-12-25T08:00:10Z,35.681400,139.767300\n"
        )
        frames = [
            RawFrame(frame_index=i, image=f"img-{i}", pts_sec=float(i), width_px=640, height_px=480)
            for i in range(12)  # frames 10 and 11 extend past GPS track end
        ]
        return track, frames

    def test_mock_detector_implements_protocol(self) -> None:
        detector = MockDetector()
        self.assertIsInstance(detector, BaseDetector)
        self.assertEqual(detector.mode, "mock")
        self.assertEqual(detector.model_name, "mock-detector")
        self.assertEqual(detector.model_version, "1.0.0")

    def test_pipeline_deterministic_and_schema_compliant(self) -> None:
        track, frames = self._make_fixtures()
        start_utc = parse_utc_iso("2026-12-25T08:00:00Z")

        def make_seq():
            counter = 0

            def _next() -> str:
                nonlocal counter
                counter += 1
                return f"det-{counter:04d}"

            return _next

        r1 = run_pipeline(
            job_id="job-123",
            detector=MockDetector(),
            gps_track=track,
            video_start_utc=start_utc,
            frames_override=frames,
            sample_interval_sec=1.0,
            id_factory=make_seq(),
        )
        r2 = run_pipeline(
            job_id="job-123",
            detector=MockDetector(),
            gps_track=track,
            video_start_utc=start_utc,
            frames_override=frames,
            sample_interval_sec=1.0,
            id_factory=make_seq(),
        )
        d1 = r1.to_dict()
        d2 = r2.to_dict()
        self.assertEqual(d1, d2)

        # Top-level schema invariants (additionalProperties: false)
        self.assertEqual(
            set(d1.keys()),
            {
                "job_id",
                "detection_mode",
                "is_mock",
                "model_name",
                "model_version",
                "policy_review_required",
                "frames_sampled",
                "frames_unmatched_gps",
                "detections",
            },
        )
        self.assertEqual(d1["detection_mode"], "mock")
        self.assertTrue(d1["is_mock"])
        self.assertEqual(d1["model_name"], "mock-detector")
        self.assertTrue(d1["policy_review_required"])
        self.assertEqual(d1["frames_sampled"], 12)
        self.assertEqual(d1["frames_unmatched_gps"], 1)  # frame 11 only (10 is exact)
        self.assertEqual(len(d1["detections"]), 4)

        seen_classes = set()
        for item in d1["detections"]:
            self.assertEqual(
                set(item.keys()),
                {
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
                },
            )
            self.assertIn(item["waste_class"], WASTE_CLASSES)
            seen_classes.add(item["waste_class"])
            self.assertIn(item["timestamp_source"], TIMESTAMP_SOURCES)
            self.assertIn(item["gps_match_status"], GPS_MATCH_STATUSES)
            self.assertRegex(item["crop_storage_key"], CROP_KEY_RE)
            self.assertEqual(set(item["bbox"].keys()), {"x1", "y1", "x2", "y2"})
            self.assertTrue(item["is_synthetic_gps"])

        self.assertEqual(seen_classes, set(WASTE_CLASSES))

    def test_confidence_threshold_filters_detections(self) -> None:
        track, frames = self._make_fixtures()
        result = run_pipeline(
            job_id="job-conf",
            detector=MockDetector(),
            gps_track=track,
            video_start_utc=parse_utc_iso("2026-12-25T08:00:00Z"),
            frames_override=frames,
            confidence_threshold=0.80,
        )
        # Only plastic_bottle (0.91) and cardboard (0.84) pass >= 0.80
        self.assertEqual(
            [d.waste_class for d in result.detections],
            ["plastic_bottle", "cardboard"],
        )

    def test_no_forbidden_imports_in_cv_pipeline(self) -> None:
        pkg_root = Path(__file__).resolve().parent.parent
        for py_file in pkg_root.rglob("*.py"):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertNotIn(
                            top,
                            FORBIDDEN_IMPORTS,
                            f"Forbidden import '{top}' in {py_file}",
                        )
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertNotIn(
                        top,
                        FORBIDDEN_IMPORTS,
                        f"Forbidden import '{top}' in {py_file}",
                    )


if __name__ == "__main__":
    unittest.main()
