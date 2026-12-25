"""Tests for YoloDetector protocol compliance, class mapping, and provenance."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from cv_pipeline import (
    BaseDetector,
    DetectorUnavailableError,
    RawFrame,
    YoloDetector,
    create_detector,
    parse_gps_csv_text,
    parse_utc_iso,
    run_pipeline,
)
from cv_pipeline.models import FrameContext


class _FakeModel:
    def __init__(self, outputs) -> None:
        self._outputs = outputs

    def __call__(self, frame_image):
        del frame_image
        return self._outputs


class TestYoloDetector(unittest.TestCase):
    def _context(self) -> FrameContext:
        return FrameContext(
            frame_index=0,
            frame_pts_sec=0.0,
            timestamp_source="pts",
            frame_utc=parse_utc_iso("2026-12-25T08:00:00Z"),
        )

    def test_protocol_and_factory_compliance(self) -> None:
        det = create_detector("real", model_name="yolov8n", model_version="8.2.0")
        self.assertIsInstance(det, BaseDetector)
        self.assertIsInstance(det, YoloDetector)
        self.assertEqual(det.mode, "real")
        self.assertEqual(det.model_name, "yolov8n")
        self.assertEqual(det.model_version, "8.2.0")

        mock_det = create_detector("mock")
        self.assertEqual(mock_det.mode, "mock")

        with self.assertRaises(ValueError):
            create_detector("unknown")

    def test_class_mapping_unmapped_ignoring_and_confidence_filter(self) -> None:
        fake_outputs = [
            {"label": "bottle", "confidence": 0.88, "bbox": (10, 20, 50, 90)},
            {"label": "box", "confidence": 0.62, "bbox": (60, 20, 120, 80)},
            {"label": "handbag", "confidence": 0.55, "bbox": (5, 5, 45, 55)},
            {"label": "cup", "confidence": 0.45, "bbox": (100, 100, 130, 140)},
            # Unmapped COCO label must be ignored
            {"label": "person", "confidence": 0.99, "bbox": (0, 0, 200, 300)},
            # Below confidence threshold (0.35) must be ignored
            {"label": "bottle", "confidence": 0.20, "bbox": (15, 25, 35, 60)},
        ]
        detector = YoloDetector(
            confidence_threshold=0.35,
            model_loader=lambda: _FakeModel(fake_outputs),
        )
        results = detector.detect(frame_image=None, context=self._context())
        self.assertEqual(
            [r.waste_class for r in results],
            ["plastic_bottle", "cardboard", "plastic_bag", "other_litter"],
        )
        self.assertAlmostEqual(results[0].confidence, 0.88, places=6)

    def test_real_mode_pipeline_provenance_invariants(self) -> None:
        fake_outputs = [
            {"label": "bottle", "confidence": 0.90, "bbox": (10, 20, 40, 80)},
        ]
        detector = YoloDetector(
            model_name="yolov8n",
            model_version="8.2.0",
            model_loader=lambda: _FakeModel(fake_outputs),
        )
        track = parse_gps_csv_text(
            "timestamp_utc,latitude,longitude\n"
            "2026-12-25T08:00:00Z,35.681200,139.767100\n"
            "2026-12-25T08:00:05Z,35.681300,139.767200\n"
        )
        result = run_pipeline(
            job_id="job-real-1",
            detector=detector,
            gps_track=track,
            video_start_utc=parse_utc_iso("2026-12-25T08:00:00Z"),
            frames_override=[RawFrame(frame_index=0, image="f0", pts_sec=0.0)],
        )
        payload = result.to_dict()
        self.assertEqual(payload["detection_mode"], "real")
        self.assertFalse(payload["is_mock"])
        self.assertTrue(payload["policy_review_required"])
        self.assertEqual(payload["model_name"], "yolov8n")
        self.assertEqual(payload["model_version"], "8.2.0")
        self.assertEqual(len(payload["detections"]), 1)
        self.assertEqual(payload["detections"][0]["waste_class"], "plastic_bottle")

    def test_missing_ultralytics_raises_never_falls_back_to_mock(self) -> None:
        detector = YoloDetector(weights_path="yolov8n.pt")
        with patch.dict("sys.modules", {"ultralytics": None}):
            with self.assertRaises(DetectorUnavailableError) as ctx:
                detector.detect(frame_image=None, context=self._context())
            self.assertIn("ultralytics", str(ctx.exception).lower())
            self.assertNotEqual(detector.mode, "mock")


if __name__ == "__main__":
    unittest.main()
