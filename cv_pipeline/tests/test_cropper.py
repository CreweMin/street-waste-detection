"""Tests for annotated evidence JPEG cropper and path traversal protection."""

from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from cv_pipeline.cropper import make_crop_writer, resolve_crop_path, save_evidence_crop
from cv_pipeline.models import BoundingBox, CvPipelineError

CROP_KEY_RE = re.compile(r"^crops/[^/]+/[^/]+\.jpg$")


class TestCropper(unittest.TestCase):
    def test_saves_valid_annotated_jpeg_crop(self) -> None:
        frame = np.full((240, 320, 3), 128, dtype=np.uint8)
        bbox = BoundingBox(x1=50.0, y1=60.0, x2=150.0, y2=140.0)

        with tempfile.TemporaryDirectory() as tmpdir:
            key = save_evidence_crop(
                media_root=tmpdir,
                job_id="job-001",
                detection_id="det-001",
                frame_image=frame,
                bbox=bbox,
                waste_class="plastic_bottle",
                confidence=0.91,
                padding_px=10,
                jpeg_quality=90,
            )
            self.assertEqual(key, "crops/job-001/det-001.jpg")
            self.assertRegex(key, CROP_KEY_RE)

            crop_path = Path(tmpdir) / key
            self.assertTrue(crop_path.is_file())
            self.assertGreater(crop_path.stat().st_size, 0)

            with Image.open(crop_path) as img:
                self.assertEqual(img.format, "JPEG")
                # Expected width: (150-50)+2*10=120, height: (140-60)+2*10=100
                self.assertEqual(img.size, (120, 100))

    def test_make_crop_writer_integrates_with_pipeline_signature(self) -> None:
        frame = np.zeros((100, 100, 3), dtype=np.uint8)
        bbox = BoundingBox(x1=10.0, y1=10.0, x2=40.0, y2=40.0)

        with tempfile.TemporaryDirectory() as tmpdir:
            writer = make_crop_writer(tmpdir, padding_px=5)
            key = writer("job-abc", "det-xyz", frame, bbox, "cardboard")
            self.assertEqual(key, "crops/job-abc/det-xyz.jpg")
            self.assertTrue((Path(tmpdir) / key).is_file())

    def test_path_traversal_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            for bad_job, bad_det in (
                ("../escape", "det-1"),
                ("job-1", "../../etc/passwd"),
                ("job/sub", "det-1"),
                ("job-1", "det\\bad"),
                ("..", "det-1"),
                ("job-1", "det\x00bad"),
            ):
                with self.assertRaises(CvPipelineError) as ctx:
                    resolve_crop_path(tmpdir, bad_job, bad_det)
                self.assertEqual(ctx.exception.error_code, "INVALID_PATH")


if __name__ == "__main__":
    unittest.main()
