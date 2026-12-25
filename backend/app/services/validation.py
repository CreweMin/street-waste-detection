"""Upload, GPS CSV, and parameter validation helpers."""

import csv
from dataclasses import dataclass
from datetime import datetime, timezone
import io
import math
from pathlib import PurePath
import re
from typing import List, Optional, Tuple

from app.errors import (
    FILE_TOO_LARGE,
    INVALID_FILE_TYPE,
    INVALID_GPS_CSV,
    MISSING_VIDEO_START_TIME,
    AppError,
)


REQUIRED_GPS_COLUMNS = ("timestamp_utc", "latitude", "longitude")
ALLOWED_VIDEO_EXTENSIONS = frozenset({".mp4"})
ALLOWED_CSV_EXTENSIONS = frozenset({".csv"})
ALLOWED_VIDEO_MIME_TYPES = frozenset(
    {"video/mp4", "application/octet-stream", ""}
)
ALLOWED_DETECTION_MODES = frozenset({"mock", "real"})

_ISO_UTC_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]00:00)$"
)
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


@dataclass(frozen=True)
class ValidatedGpsPoint:
    """Normalized GPS track row validated from CSV."""

    seq_index: int
    timestamp_utc: str
    parsed_timestamp: datetime
    latitude: float
    longitude: float
    is_synthetic: bool = True


def sanitize_original_filename(filename: Optional[str]) -> str:
    """Return a display-only sanitized filename without paths or control chars."""
    if not filename:
        return "upload.mp4"
    # Strip any Unix/Windows directory components.
    normalized = filename.replace("\\", "/")
    base_name = PurePath(normalized).name
    cleaned = _CONTROL_CHARS_RE.sub("", base_name).strip()
    if not cleaned or cleaned in (".", ".."):
        return "upload.mp4"
    return cleaned[:255]


def _extract_extension(filename: Optional[str]) -> str:
    if not filename:
        return ""
    normalized = filename.replace("\\", "/")
    return PurePath(normalized).suffix.lower()


def validate_video_file(
    filename: Optional[str],
    size_bytes: int,
    max_bytes: int,
    content_type: Optional[str] = None,
) -> str:
    """Validate uploaded video extension, size limit, and MIME type."""
    ext = _extract_extension(filename)
    if ext not in ALLOWED_VIDEO_EXTENSIONS:
        raise AppError(
            status_code=400,
            code=INVALID_FILE_TYPE,
            message="Only .mp4 video files are accepted.",
            details={"filename": sanitize_original_filename(filename), "allowed": [".mp4"]},
        )
    if size_bytes <= 0:
        raise AppError(
            status_code=400,
            code=INVALID_FILE_TYPE,
            message="Uploaded video file is empty.",
            details={"filename": sanitize_original_filename(filename)},
        )
    if size_bytes > max_bytes:
        raise AppError(
            status_code=413,
            code=FILE_TOO_LARGE,
            message=f"Video file exceeds maximum allowed size of {max_bytes} bytes.",
            details={"file_size_bytes": size_bytes, "max_bytes": max_bytes},
        )
    normalized_mime = (content_type or "").split(";", 1)[0].strip().lower()
    if normalized_mime not in ALLOWED_VIDEO_MIME_TYPES:
        raise AppError(
            status_code=400,
            code=INVALID_FILE_TYPE,
            message=f"Unsupported video content type '{normalized_mime}'. Expected 'video/mp4'.",
            details={"content_type": normalized_mime},
        )
    return "video/mp4"


def validate_gps_csv_file(
    filename: Optional[str],
    size_bytes: int,
    max_bytes: int,
) -> None:
    """Validate uploaded GPS CSV extension and size limit."""
    ext = _extract_extension(filename)
    if ext not in ALLOWED_CSV_EXTENSIONS:
        raise AppError(
            status_code=400,
            code=INVALID_FILE_TYPE,
            message="Only .csv GPS track files are accepted.",
            details={"filename": sanitize_original_filename(filename), "allowed": [".csv"]},
        )
    if size_bytes <= 0:
        raise AppError(
            status_code=400,
            code=INVALID_GPS_CSV,
            message="Uploaded GPS CSV file is empty.",
            details={"filename": sanitize_original_filename(filename)},
        )
    if size_bytes > max_bytes:
        raise AppError(
            status_code=413,
            code=FILE_TOO_LARGE,
            message=f"GPS CSV file exceeds maximum allowed size of {max_bytes} bytes.",
            details={"file_size_bytes": size_bytes, "max_bytes": max_bytes},
        )


def parse_iso_utc(
    value: str,
    field_name: str = "timestamp_utc",
    error_code: str = INVALID_GPS_CSV,
    status_code: int = 400,
) -> Tuple[datetime, str]:
    """Parse strict ISO 8601 UTC timestamp (`Z` or `+00:00` suffix required)."""
    if not isinstance(value, str):
        raise AppError(
            status_code=status_code,
            code=error_code,
            message=f"Field '{field_name}' must be an ISO 8601 UTC string.",
            details={"field": field_name},
        )
    raw = value.strip()
    if not _ISO_UTC_RE.match(raw):
        raise AppError(
            status_code=status_code,
            code=error_code,
            message=(
                f"Invalid UTC timestamp for '{field_name}': '{raw}'. "
                "Expected strict ISO 8601 UTC (e.g. 2026-12-25T08:00:00Z)."
            ),
            details={"field": field_name, "value": raw},
        )
    iso_candidate = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        dt = datetime.fromisoformat(iso_candidate)
    except ValueError as exc:
        raise AppError(
            status_code=status_code,
            code=error_code,
            message=f"Invalid calendar timestamp for '{field_name}': '{raw}'.",
            details={"field": field_name, "value": raw},
        ) from exc
    if dt.tzinfo is None or dt.utcoffset() != timezone.utc.utcoffset(dt):
        raise AppError(
            status_code=status_code,
            code=error_code,
            message=f"Timestamp '{field_name}' must be in UTC.",
            details={"field": field_name, "value": raw},
        )
    dt_utc = dt.astimezone(timezone.utc)
    normalized = dt_utc.isoformat().replace("+00:00", "Z")
    return dt_utc, normalized


def validate_video_start_utc(video_start_utc: Optional[str]) -> Tuple[datetime, str, str]:
    """Validate required `video_start_utc` form field for MVP uploads."""
    if video_start_utc is None or not video_start_utc.strip():
        raise AppError(
            status_code=422,
            code=MISSING_VIDEO_START_TIME,
            message=(
                "Missing 'video_start_utc'. Provide an ISO 8601 UTC start timestamp "
                "(e.g. 2026-12-25T08:00:00Z)."
            ),
            details={"field": "video_start_utc"},
        )
    dt_utc, normalized = parse_iso_utc(
        video_start_utc,
        field_name="video_start_utc",
        error_code=MISSING_VIDEO_START_TIME,
        status_code=422,
    )
    return dt_utc, normalized, "user_supplied"


def _parse_bounded_float(
    raw: str,
    field_name: str,
    min_val: float,
    max_val: float,
    row_number: int,
) -> float:
    text = (raw or "").strip()
    try:
        value = float(text)
    except ValueError as exc:
        raise AppError(
            status_code=400,
            code=INVALID_GPS_CSV,
            message=f"Row {row_number}: '{field_name}' must be a valid number.",
            details={"row": row_number, "field": field_name, "value": raw},
        ) from exc
    if not math.isfinite(value) or value < min_val or value > max_val:
        raise AppError(
            status_code=400,
            code=INVALID_GPS_CSV,
            message=(
                f"Row {row_number}: '{field_name}' must be between "
                f"{min_val} and {max_val}."
            ),
            details={
                "row": row_number,
                "field": field_name,
                "value": raw,
                "min": min_val,
                "max": max_val,
            },
        )
    return value


def _parse_is_synthetic(raw: Optional[str], row_number: int) -> bool:
    if raw is None or raw.strip() == "":
        return True
    normalized = raw.strip().lower()
    if normalized in ("true", "1", "yes"):
        return True
    if normalized in ("false", "0", "no"):
        # MVP contract requires synthetic labeling for uploaded CSV tracks.
        return True
    raise AppError(
        status_code=400,
        code=INVALID_GPS_CSV,
        message=f"Row {row_number}: 'is_synthetic' must be a boolean value.",
        details={"row": row_number, "field": "is_synthetic", "value": raw},
    )


def validate_and_parse_gps_csv(
    raw_bytes: bytes,
    max_bytes: int,
) -> List[ValidatedGpsPoint]:
    """Validate and parse UTF-8 GPS CSV bytes into chronologically sorted points."""
    if len(raw_bytes) == 0:
        raise AppError(
            status_code=400,
            code=INVALID_GPS_CSV,
            message="GPS CSV file is empty.",
        )
    if len(raw_bytes) > max_bytes:
        raise AppError(
            status_code=413,
            code=FILE_TOO_LARGE,
            message=f"GPS CSV file exceeds maximum allowed size of {max_bytes} bytes.",
            details={"file_size_bytes": len(raw_bytes), "max_bytes": max_bytes},
        )
    try:
        decoded = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AppError(
            status_code=400,
            code=INVALID_GPS_CSV,
            message="GPS CSV must be valid UTF-8 text.",
        ) from exc

    stream = io.StringIO(decoded, newline="")
    reader = csv.DictReader(stream)
    if reader.fieldnames is None:
        raise AppError(
            status_code=400,
            code=INVALID_GPS_CSV,
            message="GPS CSV is missing a header row.",
            details={"missing_columns": list(REQUIRED_GPS_COLUMNS)},
        )

    cleaned_headers = [col.strip() for col in reader.fieldnames if col is not None]
    reader.fieldnames = cleaned_headers
    missing_columns = [col for col in REQUIRED_GPS_COLUMNS if col not in cleaned_headers]
    if missing_columns:
        raise AppError(
            status_code=400,
            code=INVALID_GPS_CSV,
            message=f"GPS CSV is missing required column(s): {', '.join(missing_columns)}.",
            details={"missing_columns": missing_columns},
        )

    parsed_rows: List[Tuple[datetime, str, float, float, bool]] = []
    for row_number, row in enumerate(reader, start=2):
        # Skip completely blank trailing lines.
        if all((v is None or str(v).strip() == "") for v in row.values()):
            continue
        if None in row and row[None]:
            raise AppError(
                status_code=400,
                code=INVALID_GPS_CSV,
                message=f"Row {row_number}: unexpected extra column(s) found.",
                details={"row": row_number},
            )

        raw_ts = row.get("timestamp_utc") or ""
        dt_utc, normalized_ts = parse_iso_utc(
            raw_ts,
            field_name="timestamp_utc",
            error_code=INVALID_GPS_CSV,
            status_code=400,
        )
        lat = _parse_bounded_float(
            row.get("latitude") or "", "latitude", -90.0, 90.0, row_number
        )
        lon = _parse_bounded_float(
            row.get("longitude") or "", "longitude", -180.0, 180.0, row_number
        )
        is_synthetic = _parse_is_synthetic(row.get("is_synthetic"), row_number)
        parsed_rows.append((dt_utc, normalized_ts, lat, lon, is_synthetic))

    if not parsed_rows:
        raise AppError(
            status_code=400,
            code=INVALID_GPS_CSV,
            message="GPS CSV must contain at least one valid GPS point row.",
        )

    parsed_rows.sort(key=lambda item: item[0])
    return [
        ValidatedGpsPoint(
            seq_index=idx,
            timestamp_utc=normalized_ts,
            parsed_timestamp=dt_utc,
            latitude=lat,
            longitude=lon,
            is_synthetic=is_synthetic,
        )
        for idx, (dt_utc, normalized_ts, lat, lon, is_synthetic) in enumerate(parsed_rows)
    ]


def validate_upload_params(
    detection_mode: str,
    sample_interval_sec: float,
    confidence_threshold: float,
) -> Tuple[str, float, float]:
    """Validate optional upload job configuration parameters."""
    mode = (detection_mode or "").strip().lower()
    if mode not in ALLOWED_DETECTION_MODES:
        raise AppError(
            status_code=400,
            code=INVALID_FILE_TYPE,
            message="Invalid 'detection_mode'. Allowed values are 'mock' or 'real'.",
            details={"detection_mode": detection_mode},
        )
    if not math.isfinite(sample_interval_sec) or sample_interval_sec <= 0:
        raise AppError(
            status_code=422,
            code=INVALID_GPS_CSV,
            message="'sample_interval_sec' must be a positive number.",
            details={"sample_interval_sec": sample_interval_sec},
        )
    if not math.isfinite(confidence_threshold) or not (0.0 <= confidence_threshold <= 1.0):
        raise AppError(
            status_code=422,
            code=INVALID_GPS_CSV,
            message="'confidence_threshold' must be between 0.0 and 1.0.",
            details={"confidence_threshold": confidence_threshold},
        )
    return mode, float(sample_interval_sec), float(confidence_threshold)
