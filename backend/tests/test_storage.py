"""Unit tests for LocalMediaStorage and path traversal security (T10)."""

from pathlib import Path
import tempfile
import unittest
import uuid

from app.errors import INVALID_PATH, AppError
from app.storage.local import LocalMediaStorage, validate_uuid4


class TestLocalMediaStorage(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self._tmpdir.name) / "media"
        self.storage = LocalMediaStorage(self.root)
        self.storage.ensure_directories()

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_is_ready_creates_subdirectories(self) -> None:
        self.assertTrue(self.storage.is_ready())
        for subdir in ("videos", "gps", "crops"):
            self.assertTrue((self.root / subdir).is_dir())

    def test_save_and_delete_uuid_files(self) -> None:
        video_id = str(uuid.uuid4())
        job_id = str(uuid.uuid4())
        det_id = str(uuid.uuid4())

        video_key = self.storage.save_video(video_id, b"mp4-bytes")
        gps_key = self.storage.save_gps_csv(video_id, b"timestamp_utc,latitude,longitude\n")
        crop_key = self.storage.save_crop(job_id, det_id, b"jpeg-bytes")

        self.assertEqual(video_key, f"videos/{video_id}.mp4")
        self.assertEqual(gps_key, f"gps/{video_id}.csv")
        self.assertEqual(crop_key, f"crops/{job_id}/{det_id}.jpg")

        self.assertTrue(self.storage.exists(video_key))
        self.assertTrue(self.storage.exists(gps_key))
        self.assertTrue(self.storage.exists(crop_key))

        self.storage.cleanup_keys([video_key, gps_key, crop_key, "videos/missing.mp4"])
        self.assertFalse(self.storage.exists(video_key))
        self.assertFalse(self.storage.exists(gps_key))
        self.assertFalse(self.storage.exists(crop_key))

    def test_rejects_non_uuid4_ids(self) -> None:
        for bad_id in ("../etc/passwd", "not-a-uuid", "12345678-1234-1234-1234-123456789012", ""):
            with self.assertRaises(AppError) as ctx:
                validate_uuid4(bad_id, "detection_id")
            self.assertEqual(ctx.exception.status_code, 400)
            self.assertEqual(ctx.exception.code, INVALID_PATH)

    def test_t10_rejects_path_traversal_keys(self) -> None:
        bad_keys = [
            "",
            "   ",
            "../secret.txt",
            "crops/../../etc/passwd",
            "crops/sub/../other.jpg",
            "/etc/passwd",
            "\\etc\\passwd",
            "crops\\job\\det.jpg",
            "C:/Windows/System32/config",
            "crops/valid.jpg\x00.png",
            "videos/some-file.mp4",  # wrong subdir for resolve_crop_path
            "crops",
            "crops/",
        ]
        for key in bad_keys:
            with self.assertRaises(AppError, msg=f"Expected rejection for key={key!r}") as ctx:
                self.storage.resolve_crop_path(key)
            self.assertEqual(ctx.exception.status_code, 400)
            self.assertEqual(ctx.exception.code, INVALID_PATH)

    def test_t10_rejects_symlink_escape(self) -> None:
        outside_file = Path(self._tmpdir.name) / "outside_secret.jpg"
        outside_file.write_bytes(b"secret")

        link_path = self.root / "crops" / "escape.jpg"
        try:
            link_path.symlink_to(outside_file)
        except OSError:
            self.skipTest("Symlink creation not permitted in this environment")

        with self.assertRaises(AppError) as ctx:
            self.storage.resolve_crop_path("crops/escape.jpg")
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(ctx.exception.code, INVALID_PATH)

    def test_cleanup_keys_ignores_traversal_keys_safely(self) -> None:
        outside_file = Path(self._tmpdir.name) / "keep_me.txt"
        outside_file.write_bytes(b"important")
        self.storage.cleanup_keys(["../keep_me.txt"])
        self.assertTrue(outside_file.exists())


if __name__ == "__main__":
    unittest.main()
