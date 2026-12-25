"""Unit tests for upload & GPS CSV validation (T1, T2)."""

import unittest

from app.errors import (
    FILE_TOO_LARGE,
    INVALID_FILE_TYPE,
    INVALID_GPS_CSV,
    MISSING_VIDEO_START_TIME,
    AppError,
)
from app.services.validation import (
    sanitize_original_filename,
    validate_and_parse_gps_csv,
    validate_gps_csv_file,
    validate_upload_params,
    validate_video_file,
    validate_video_start_utc,
)


class TestValidation(unittest.TestCase):
    # --- Filename sanitization ---

    def test_sanitize_original_filename(self) -> None:
        self.assertEqual(sanitize_original_filename("../../evil/road.mp4"), "road.mp4")
        self.assertEqual(sanitize_original_filename("C:\\fakepath\\cam.mp4"), "cam.mp4")
        self.assertEqual(sanitize_original_filename("bad\x00name.mp4"), "badname.mp4")
        self.assertEqual(sanitize_original_filename(""), "upload.mp4")

    # --- T1: Video & CSV file checks ---

    def test_t1_valid_video_file(self) -> None:
        mime = validate_video_file("street.mp4", 1024, 10_000, "video/mp4")
        self.assertEqual(mime, "video/mp4")

    def test_t1_invalid_video_extension_returns_400(self) -> None:
        for bad_name in ("clip.avi", "clip.mov", "script.sh", "noext"):
            with self.assertRaises(AppError) as ctx:
                validate_video_file(bad_name, 1024, 10_000, "video/mp4")
            self.assertEqual(ctx.exception.status_code, 400)
            self.assertEqual(ctx.exception.code, INVALID_FILE_TYPE)

    def test_t1_invalid_video_mime_returns_400(self) -> None:
        with self.assertRaises(AppError) as ctx:
            validate_video_file("clip.mp4", 1024, 10_000, "text/plain")
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(ctx.exception.code, INVALID_FILE_TYPE)

    def test_t1_oversized_video_returns_413(self) -> None:
        with self.assertRaises(AppError) as ctx:
            validate_video_file("big.mp4", 5001, 5000, "video/mp4")
        self.assertEqual(ctx.exception.status_code, 413)
        self.assertEqual(ctx.exception.code, FILE_TOO_LARGE)

    def test_t1_empty_video_returns_400(self) -> None:
        with self.assertRaises(AppError) as ctx:
            validate_video_file("empty.mp4", 0, 5000, "video/mp4")
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(ctx.exception.code, INVALID_FILE_TYPE)

    def test_t1_invalid_csv_extension_returns_400(self) -> None:
        with self.assertRaises(AppError) as ctx:
            validate_gps_csv_file("track.json", 100, 5000)
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(ctx.exception.code, INVALID_FILE_TYPE)

    def test_t1_oversized_csv_returns_413(self) -> None:
        with self.assertRaises(AppError) as ctx:
            validate_gps_csv_file("track.csv", 501, 500)
        self.assertEqual(ctx.exception.status_code, 413)
        self.assertEqual(ctx.exception.code, FILE_TOO_LARGE)

    # --- T1/T2: video_start_utc ---

    def test_missing_video_start_utc_returns_422(self) -> None:
        for val in (None, "", "   "):
            with self.assertRaises(AppError) as ctx:
                validate_video_start_utc(val)
            self.assertEqual(ctx.exception.status_code, 422)
            self.assertEqual(ctx.exception.code, MISSING_VIDEO_START_TIME)

    def test_non_utc_video_start_utc_returns_422(self) -> None:
        for val in ("2026-12-25T08:00:00", "2026-12-25T08:00:00+09:00", "not-a-date"):
            with self.assertRaises(AppError) as ctx:
                validate_video_start_utc(val)
            self.assertEqual(ctx.exception.status_code, 422)
            self.assertEqual(ctx.exception.code, MISSING_VIDEO_START_TIME)

    def test_valid_video_start_utc(self) -> None:
        _dt, normalized, source = validate_video_start_utc("2026-12-25T08:00:00+00:00")
        self.assertEqual(normalized, "2026-12-25T08:00:00Z")
        self.assertEqual(source, "user_supplied")

    # --- T2: GPS CSV validation ---

    def test_t2_valid_csv_sorts_and_defaults_synthetic_true(self) -> None:
        csv_data = (
            "timestamp_utc,latitude,longitude\n"
            "2026-12-25T08:00:02Z,35.681240,139.767130\n"
            "2026-12-25T08:00:00Z,35.681236,139.767125\n"
        ).encode("utf-8")
        points = validate_and_parse_gps_csv(csv_data, max_bytes=10_000)
        self.assertEqual(len(points), 2)
        self.assertEqual(points[0].seq_index, 0)
        self.assertEqual(points[0].timestamp_utc, "2026-12-25T08:00:00Z")
        self.assertTrue(points[0].is_synthetic)
        self.assertEqual(points[1].seq_index, 1)
        self.assertTrue(points[1].is_synthetic)

    def test_t2_missing_required_columns_returns_400(self) -> None:
        csv_data = b"latitude,longitude\n35.68,139.76\n"
        with self.assertRaises(AppError) as ctx:
            validate_and_parse_gps_csv(csv_data, max_bytes=10_000)
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(ctx.exception.code, INVALID_GPS_CSV)
        self.assertEqual(ctx.exception.details.get("missing_columns"), ["timestamp_utc"])

    def test_t2_out_of_range_coords_returns_400(self) -> None:
        bad_csvs = [
            b"timestamp_utc,latitude,longitude\n2026-12-25T08:00:00Z,91.0,139.7\n",
            b"timestamp_utc,latitude,longitude\n2026-12-25T08:00:00Z,-90.1,139.7\n",
            b"timestamp_utc,latitude,longitude\n2026-12-25T08:00:00Z,35.6,180.5\n",
            b"timestamp_utc,latitude,longitude\n2026-12-25T08:00:00Z,35.6,-181.0\n",
            b"timestamp_utc,latitude,longitude\n2026-12-25T08:00:00Z,NaN,139.7\n",
            b"timestamp_utc,latitude,longitude\n2026-12-25T08:00:00Z,35.6,inf\n",
            b"timestamp_utc,latitude,longitude\n2026-12-25T08:00:00Z,abc,139.7\n",
        ]
        for raw in bad_csvs:
            with self.assertRaises(AppError, msg=f"Expected failure for {raw!r}") as ctx:
                validate_and_parse_gps_csv(raw, max_bytes=10_000)
            self.assertEqual(ctx.exception.status_code, 400)
            self.assertEqual(ctx.exception.code, INVALID_GPS_CSV)

    def test_t2_bad_timestamps_return_400(self) -> None:
        bad_csvs = [
            b"timestamp_utc,latitude,longitude\n2026-12-25T08:00:00,35.6,139.7\n",
            b"timestamp_utc,latitude,longitude\n2026-12-25T08:00:00+09:00,35.6,139.7\n",
            b"timestamp_utc,latitude,longitude\n2026-02-30T08:00:00Z,35.6,139.7\n",
            b"timestamp_utc,latitude,longitude\nnot-a-timestamp,35.6,139.7\n",
        ]
        for raw in bad_csvs:
            with self.assertRaises(AppError, msg=f"Expected failure for {raw!r}") as ctx:
                validate_and_parse_gps_csv(raw, max_bytes=10_000)
            self.assertEqual(ctx.exception.status_code, 400)
            self.assertEqual(ctx.exception.code, INVALID_GPS_CSV)

    def test_t2_empty_csv_and_header_only_return_400(self) -> None:
        for raw in (b"", b"timestamp_utc,latitude,longitude\n"):
            with self.assertRaises(AppError) as ctx:
                validate_and_parse_gps_csv(raw, max_bytes=10_000)
            self.assertEqual(ctx.exception.status_code, 400)
            self.assertEqual(ctx.exception.code, INVALID_GPS_CSV)

    def test_t2_extra_column_returns_400(self) -> None:
        raw = b"timestamp_utc,latitude,longitude\n2026-12-25T08:00:00Z,35.6,139.7,extra\n"
        with self.assertRaises(AppError) as ctx:
            validate_and_parse_gps_csv(raw, max_bytes=10_000)
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(ctx.exception.code, INVALID_GPS_CSV)

    def test_t2_explicit_is_synthetic_false_stays_labeled_true_in_mvp(self) -> None:
        raw = (
            b"timestamp_utc,latitude,longitude,is_synthetic\n"
            b"2026-12-25T08:00:00Z,35.6,139.7,false\n"
        )
        points = validate_and_parse_gps_csv(raw, max_bytes=10_000)
        self.assertEqual(len(points), 1)
        self.assertTrue(points[0].is_synthetic)

    # --- Upload params ---

    def test_upload_params_validation(self) -> None:
        mode, interval, conf = validate_upload_params("mock", 1.0, 0.35)
        self.assertEqual((mode, interval, conf), ("mock", 1.0, 0.35))

        with self.assertRaises(AppError):
            validate_upload_params("invalid", 1.0, 0.35)
        with self.assertRaises(AppError):
            validate_upload_params("mock", 0.0, 0.35)
        with self.assertRaises(AppError):
            validate_upload_params("mock", 1.0, 1.5)


if __name__ == "__main__":
    unittest.main()
