"""UTC GPS CSV parsing, timeline overlap validation, linear interpolation, and Haversine distance."""

from __future__ import annotations

import bisect
import csv
import io
import math
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Union

from .models import (
    GpsMatch,
    GpsPoint,
    GpsTimelineMismatchError,
    GpsTrack,
    InvalidGpsCsvError,
    parse_utc_iso,
)

REQUIRED_CSV_COLUMNS = ("timestamp_utc", "latitude", "longitude")
EARTH_RADIUS_METERS = 6371000.0


def haversine_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in meters between two WGS84 coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return EARTH_RADIUS_METERS * c


def _parse_is_synthetic(raw_value: str, row_num: int) -> bool:
    normalized = raw_value.strip().lower()
    if normalized in ("", "true", "1", "yes"):
        return True
    if normalized in ("false", "0", "no"):
        raise InvalidGpsCsvError(
            f"Row {row_num}: is_synthetic must be true in MVP (got '{raw_value}')."
        )
    raise InvalidGpsCsvError(
        f"Row {row_num}: invalid boolean for is_synthetic: '{raw_value}'."
    )


def parse_gps_csv_text(csv_text: str) -> GpsTrack:
    """Parse and strictly validate UTC GPS CSV text into a sorted ``GpsTrack``."""
    reader = csv.DictReader(io.StringIO(csv_text))
    if not reader.fieldnames:
        raise InvalidGpsCsvError("GPS CSV is empty or missing header row.")

    headers = {name.strip() for name in reader.fieldnames if name is not None}
    missing = [col for col in REQUIRED_CSV_COLUMNS if col not in headers]
    if missing:
        raise InvalidGpsCsvError(
            f"GPS CSV is missing required column(s): {', '.join(missing)}."
        )

    parsed_rows = []
    has_is_synthetic = "is_synthetic" in headers

    for row_num, row in enumerate(reader, start=2):
        # Skip completely blank trailing lines
        if all((v is None or str(v).strip() == "") for v in row.values()):
            continue

        raw_ts = row.get("timestamp_utc")
        raw_lat = row.get("latitude")
        raw_lon = row.get("longitude")
        if raw_ts is None or raw_lat is None or raw_lon is None:
            raise InvalidGpsCsvError(f"Row {row_num}: missing required GPS field value.")

        try:
            ts_utc = parse_utc_iso(raw_ts)
        except ValueError as exc:
            raise InvalidGpsCsvError(f"Row {row_num}: invalid UTC timestamp: {exc}") from exc

        try:
            lat = float(raw_lat.strip())
            lon = float(raw_lon.strip())
        except ValueError as exc:
            raise InvalidGpsCsvError(
                f"Row {row_num}: latitude/longitude must be numeric."
            ) from exc

        if not math.isfinite(lat) or not (-90.0 <= lat <= 90.0):
            raise InvalidGpsCsvError(
                f"Row {row_num}: latitude out of bounds [-90, 90]: {lat}."
            )
        if not math.isfinite(lon) or not (-180.0 <= lon <= 180.0):
            raise InvalidGpsCsvError(
                f"Row {row_num}: longitude out of bounds [-180, 180]: {lon}."
            )

        is_synthetic = True
        if has_is_synthetic:
            is_synthetic = _parse_is_synthetic(str(row.get("is_synthetic") or ""), row_num)

        parsed_rows.append((ts_utc, lat, lon, is_synthetic))

    if not parsed_rows:
        raise InvalidGpsCsvError("GPS CSV contains no data rows.")

    parsed_rows.sort(key=lambda item: item[0])

    points: List[GpsPoint] = [
        GpsPoint(
            seq_index=idx,
            timestamp_utc=ts_utc,
            latitude=lat,
            longitude=lon,
            is_synthetic=is_synthetic,
        )
        for idx, (ts_utc, lat, lon, is_synthetic) in enumerate(parsed_rows)
    ]
    return GpsTrack(points=points, gps_source="synthetic_csv", is_synthetic=True)


def load_gps_csv(csv_path: Union[str, Path]) -> GpsTrack:
    """Read and validate a UTC GPS CSV file from disk."""
    path = Path(csv_path)
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise InvalidGpsCsvError(f"Failed to read GPS CSV '{path}': {exc}") from exc
    return parse_gps_csv_text(text)


def compute_frame_utc(
    video_start_utc: datetime,
    frame_pts_sec: float,
    gps_time_offset_sec: float = 0.0,
) -> datetime:
    """Compute aligned frame UTC timestamp.

    Formula: ``frame_utc = video_start_utc + timedelta(seconds=frame_pts_sec + gps_time_offset_sec)``.
    """
    if video_start_utc.tzinfo is None or video_start_utc.utcoffset().total_seconds() != 0.0:
        raise ValueError("video_start_utc must be timezone-aware UTC.")
    return video_start_utc + timedelta(seconds=frame_pts_sec + gps_time_offset_sec)


def validate_timeline_overlap(
    track: GpsTrack,
    video_start_utc: datetime,
    video_duration_sec: float,
    gps_time_offset_sec: float = 0.0,
) -> None:
    """Ensure the aligned video UTC span overlaps the GPS track span.

    Raises ``GpsTimelineMismatchError`` when there is zero overlap.
    """
    if video_duration_sec < 0.0 or not math.isfinite(video_duration_sec):
        raise ValueError(f"video_duration_sec must be finite and >= 0.0, got {video_duration_sec}.")

    aligned_start = compute_frame_utc(video_start_utc, 0.0, gps_time_offset_sec)
    aligned_end = compute_frame_utc(video_start_utc, video_duration_sec, gps_time_offset_sec)
    gps_start = track.points[0].timestamp_utc
    gps_end = track.points[-1].timestamp_utc

    if aligned_end < gps_start or aligned_start > gps_end:
        raise GpsTimelineMismatchError(
            "Aligned video timeline "
            f"[{aligned_start.isoformat()} .. {aligned_end.isoformat()}] "
            "does not overlap GPS track "
            f"[{gps_start.isoformat()} .. {gps_end.isoformat()}]."
        )


def match_frame_to_gps(
    frame_utc: datetime,
    track: GpsTrack,
    max_gps_gap_sec: float = 10.0,
) -> GpsMatch:
    """Match a frame UTC timestamp to a sorted ``GpsTrack``.

    - Exact timestamp match -> ``gps_match_status="exact"``
    - Between adjacent points within ``max_gps_gap_sec`` -> linear interpolation
      with ``gps_match_status="interpolated"``
    - Outside track bounds or inside a gap exceeding ``max_gps_gap_sec`` ->
      ``latitude=None, longitude=None, gps_match_status="unmatched"``.
    """
    if max_gps_gap_sec < 0.0 or not math.isfinite(max_gps_gap_sec):
        raise ValueError(f"max_gps_gap_sec must be finite and >= 0.0, got {max_gps_gap_sec}.")

    points = track.points
    timestamps = [pt.timestamp_utc for pt in points]
    idx = bisect.bisect_left(timestamps, frame_utc)

    # Exact match at idx
    if idx < len(points) and points[idx].timestamp_utc == frame_utc:
        pt = points[idx]
        return GpsMatch(
            latitude=pt.latitude,
            longitude=pt.longitude,
            gps_match_status="exact",
            is_synthetic_gps=True,
        )

    # Outside track bounds
    if idx == 0 or idx >= len(points):
        return GpsMatch(
            latitude=None,
            longitude=None,
            gps_match_status="unmatched",
            is_synthetic_gps=True,
        )

    prev_pt = points[idx - 1]
    next_pt = points[idx]
    gap_sec = (next_pt.timestamp_utc - prev_pt.timestamp_utc).total_seconds()
    if gap_sec <= 0.0 or gap_sec > max_gps_gap_sec:
        return GpsMatch(
            latitude=None,
            longitude=None,
            gps_match_status="unmatched",
            is_synthetic_gps=True,
        )

    alpha = (frame_utc - prev_pt.timestamp_utc).total_seconds() / gap_sec
    lat = prev_pt.latitude + alpha * (next_pt.latitude - prev_pt.latitude)
    lon = prev_pt.longitude + alpha * (next_pt.longitude - prev_pt.longitude)
    return GpsMatch(
        latitude=lat,
        longitude=lon,
        gps_match_status="interpolated",
        is_synthetic_gps=True,
    )
