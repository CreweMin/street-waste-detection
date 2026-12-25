"""Tests for T3 (UTC alignment & overlap) and T4 (GPS interpolation & unmatched)."""

from __future__ import annotations

import unittest

from cv_pipeline.gps_sync import (
    compute_frame_utc,
    haversine_distance_m,
    match_frame_to_gps,
    parse_gps_csv_text,
    validate_timeline_overlap,
)
from cv_pipeline.models import (
    GpsTimelineMismatchError,
    InvalidGpsCsvError,
    format_utc_iso,
    parse_utc_iso,
)


class TestGpsCsvParsing(unittest.TestCase):
    def test_parses_sorts_and_validates_contract_dict(self) -> None:
        # Intentionally out of chronological order
        csv_text = (
            "timestamp_utc,latitude,longitude,is_synthetic\n"
            "2026-12-25T08:00:10Z,35.681400,139.767300,true\n"
            "2026-12-25T08:00:00Z,35.681200,139.767100,true\n"
            "2026-12-25T08:00:05+00:00,35.681300,139.767200,1\n"
        )
        track = parse_gps_csv_text(csv_text)
        self.assertEqual(len(track.points), 3)
        self.assertEqual([p.seq_index for p in track.points], [0, 1, 2])
        self.assertEqual(format_utc_iso(track.points[0].timestamp_utc), "2026-12-25T08:00:00.000000Z")
        self.assertEqual(format_utc_iso(track.points[2].timestamp_utc), "2026-12-25T08:00:10.000000Z")

        payload = track.to_dict()
        self.assertEqual(set(payload.keys()), {"gps_source", "is_synthetic", "points"})
        self.assertEqual(payload["gps_source"], "synthetic_csv")
        self.assertTrue(payload["is_synthetic"])
        for pt in payload["points"]:
            self.assertEqual(
                set(pt.keys()),
                {"seq_index", "timestamp_utc", "latitude", "longitude", "is_synthetic"},
            )
            self.assertTrue(pt["is_synthetic"])

    def test_rejects_naive_and_non_utc_timestamps(self) -> None:
        naive_csv = "timestamp_utc,latitude,longitude\n2026-12-25T08:00:00,35.68,139.76\n"
        with self.assertRaises(InvalidGpsCsvError):
            parse_gps_csv_text(naive_csv)

        jst_csv = "timestamp_utc,latitude,longitude\n2026-12-25T17:00:00+09:00,35.68,139.76\n"
        with self.assertRaises(InvalidGpsCsvError):
            parse_gps_csv_text(jst_csv)

    def test_rejects_out_of_bounds_coordinates(self) -> None:
        bad_lat = "timestamp_utc,latitude,longitude\n2026-12-25T08:00:00Z,91.0,139.76\n"
        with self.assertRaises(InvalidGpsCsvError):
            parse_gps_csv_text(bad_lat)

        bad_lon = "timestamp_utc,latitude,longitude\n2026-12-25T08:00:00Z,35.68,-181.0\n"
        with self.assertRaises(InvalidGpsCsvError):
            parse_gps_csv_text(bad_lon)

    def test_rejects_missing_columns_and_non_synthetic_flag(self) -> None:
        missing_col = "timestamp_utc,latitude\n2026-12-25T08:00:00Z,35.68\n"
        with self.assertRaises(InvalidGpsCsvError):
            parse_gps_csv_text(missing_col)

        non_synthetic = (
            "timestamp_utc,latitude,longitude,is_synthetic\n"
            "2026-12-25T08:00:00Z,35.68,139.76,false\n"
        )
        with self.assertRaises(InvalidGpsCsvError):
            parse_gps_csv_text(non_synthetic)


class TestT3UtcAlignment(unittest.TestCase):
    def setUp(self) -> None:
        self.video_start = parse_utc_iso("2026-12-25T08:00:00Z")
        self.track = parse_gps_csv_text(
            "timestamp_utc,latitude,longitude\n"
            "2026-12-25T08:00:00Z,35.681200,139.767100\n"
            "2026-12-25T08:00:10Z,35.681300,139.767200\n"
            "2026-12-25T08:00:20Z,35.681400,139.767300\n"
        )

    def test_offsets_zero_plus5_minus5(self) -> None:
        cases = [
            (0.0, 5.0, "2026-12-25T08:00:05.000000Z"),
            (5.0, 5.0, "2026-12-25T08:00:10.000000Z"),
            (-5.0, 10.0, "2026-12-25T08:00:05.000000Z"),
        ]
        for offset, pts, expected in cases:
            aligned = compute_frame_utc(self.video_start, pts, offset)
            self.assertEqual(format_utc_iso(aligned), expected)

        # Verify overlap passes for all three offsets with 10s video
        for offset in (0.0, 5.0, -5.0):
            validate_timeline_overlap(
                self.track,
                self.video_start,
                video_duration_sec=10.0,
                gps_time_offset_sec=offset,
            )

    def test_zero_overlap_raises_timeline_mismatch(self) -> None:
        far_future_start = parse_utc_iso("2026-12-25T09:00:00Z")
        with self.assertRaises(GpsTimelineMismatchError) as ctx:
            validate_timeline_overlap(
                self.track,
                far_future_start,
                video_duration_sec=10.0,
                gps_time_offset_sec=0.0,
            )
        self.assertEqual(ctx.exception.error_code, "GPS_TIMELINE_MISMATCH")

        # Offset pushing a valid video completely before the GPS track
        with self.assertRaises(GpsTimelineMismatchError):
            validate_timeline_overlap(
                self.track,
                self.video_start,
                video_duration_sec=10.0,
                gps_time_offset_sec=-120.0,
            )


class TestT4GpsMatchingAndInterpolation(unittest.TestCase):
    def setUp(self) -> None:
        # 10s gap (valid), followed by 25s gap (exceeds default max_gps_gap_sec=10.0)
        self.track = parse_gps_csv_text(
            "timestamp_utc,latitude,longitude\n"
            "2026-12-25T08:00:00Z,35.681200,139.767100\n"
            "2026-12-25T08:00:10Z,35.681400,139.767300\n"
            "2026-12-25T08:00:35Z,35.681900,139.767800\n"
        )

    def test_exact_match(self) -> None:
        m = match_frame_to_gps(parse_utc_iso("2026-12-25T08:00:10Z"), self.track)
        self.assertEqual(m.gps_match_status, "exact")
        self.assertAlmostEqual(m.latitude, 35.681400, places=9)
        self.assertAlmostEqual(m.longitude, 139.767300, places=9)
        self.assertTrue(m.is_synthetic_gps)

    def test_linear_interpolation_within_half_meter(self) -> None:
        # Midpoint between 08:00:00Z and 08:00:10Z
        m = match_frame_to_gps(parse_utc_iso("2026-12-25T08:00:05Z"), self.track)
        self.assertEqual(m.gps_match_status, "interpolated")
        expected_lat = 35.681300
        expected_lon = 139.767200
        dist_m = haversine_distance_m(m.latitude, m.longitude, expected_lat, expected_lon)
        self.assertLessEqual(dist_m, 0.5)

    def test_gap_exceeded_and_out_of_bounds_are_unmatched_none(self) -> None:
        # Inside 25s gap (> 10s default)
        gap_match = match_frame_to_gps(parse_utc_iso("2026-12-25T08:00:20Z"), self.track)
        self.assertEqual(gap_match.gps_match_status, "unmatched")
        self.assertIsNone(gap_match.latitude)
        self.assertIsNone(gap_match.longitude)

        # Before track start
        before = match_frame_to_gps(parse_utc_iso("2026-12-25T07:59:59Z"), self.track)
        self.assertEqual(before.gps_match_status, "unmatched")
        self.assertIsNone(before.latitude)
        self.assertIsNone(before.longitude)

        # After track end
        after = match_frame_to_gps(parse_utc_iso("2026-12-25T08:00:36Z"), self.track)
        self.assertEqual(after.gps_match_status, "unmatched")
        self.assertIsNone(after.latitude)
        self.assertIsNone(after.longitude)


if __name__ == "__main__":
    unittest.main()
