"""Core dataclasses, canonical enums, UTC helpers, and exceptions for cv_pipeline.

This module is pure Python (standard library only) and produces exact
contract-compliant dicts matching ``contracts/schemas/``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

WASTE_CLASSES: Tuple[str, ...] = (
    "plastic_bottle",
    "cardboard",
    "plastic_bag",
    "other_litter",
)
DETECTION_MODES: Tuple[str, ...] = ("mock", "real")
GPS_MATCH_STATUSES: Tuple[str, ...] = ("exact", "interpolated", "unmatched")
TIMESTAMP_SOURCES: Tuple[str, ...] = ("pts", "fps_fallback")
GPS_SOURCES: Tuple[str, ...] = ("synthetic_csv",)


class CvPipelineError(Exception):
    """Base exception for errors raised by the pure Python CV pipeline."""

    error_code: str = "INTERNAL_ERROR"

    def __init__(self, message: str, *, error_code: Optional[str] = None) -> None:
        super().__init__(message)
        if error_code is not None:
            self.error_code = error_code


class InvalidGpsCsvError(CvPipelineError):
    """Raised when a GPS CSV file cannot be parsed or fails validation."""

    error_code: str = "INVALID_GPS_CSV"


class GpsTimelineMismatchError(CvPipelineError):
    """Raised when the aligned video UTC span has zero overlap with the GPS track."""

    error_code: str = "GPS_TIMELINE_MISMATCH"


class VideoReadError(CvPipelineError):
    """Raised when video metadata or frames cannot be read."""

    error_code: str = "INTERNAL_ERROR"


def parse_utc_iso(value: str) -> datetime:
    """Strictly parse an ISO 8601 UTC timestamp string.

    Accepts ``Z``/``z`` or ``+00:00``/``-00:00`` suffixes. Rejects naive
    timestamps and non-UTC timezone offsets to avoid silent timezone drift.
    """
    if not isinstance(value, str):
        raise ValueError("Timestamp must be a string.")
    raw = value.strip()
    if not raw:
        raise ValueError("Timestamp string is empty.")

    if raw.endswith(("Z", "z")):
        normalized = raw[:-1] + "+00:00"
    else:
        normalized = raw

    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        raise ValueError(f"Timestamp '{value}' must include an explicit UTC timezone.")
    offset = dt.utcoffset()
    if offset is None or offset.total_seconds() != 0.0:
        raise ValueError(f"Timestamp '{value}' must be in UTC (Z or +00:00).")
    return dt.astimezone(timezone.utc)


def format_utc_iso(dt: datetime) -> str:
    """Format a timezone-aware UTC datetime as ISO 8601 ending in ``Z``."""
    if dt.tzinfo is None:
        raise ValueError("Datetime must be timezone-aware UTC.")
    offset = dt.utcoffset()
    if offset is None or offset.total_seconds() != 0.0:
        dt = dt.astimezone(timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


@dataclass(frozen=True)
class BoundingBox:
    """Axis-aligned pixel bounding box ``(x1, y1, x2, y2)``."""

    x1: float
    y1: float
    x2: float
    y2: float

    def __post_init__(self) -> None:
        for name, val in (("x1", self.x1), ("y1", self.y1), ("x2", self.x2), ("y2", self.y2)):
            if not math.isfinite(val) or val < 0.0:
                raise ValueError(f"BoundingBox.{name} must be a finite number >= 0.0, got {val}.")
        if self.x2 < self.x1 or self.y2 < self.y1:
            raise ValueError(
                f"BoundingBox coordinates must satisfy x2 >= x1 and y2 >= y1, got {self}."
            )

    def to_dict(self) -> Dict[str, float]:
        return {
            "x1": float(self.x1),
            "y1": float(self.y1),
            "x2": float(self.x2),
            "y2": float(self.y2),
        }


@dataclass(frozen=True)
class GpsPoint:
    """A validated UTC GPS track point."""

    seq_index: int
    timestamp_utc: datetime
    latitude: float
    longitude: float
    is_synthetic: bool = True

    def __post_init__(self) -> None:
        if self.seq_index < 0:
            raise ValueError(f"seq_index must be >= 0, got {self.seq_index}.")
        if self.timestamp_utc.tzinfo is None or self.timestamp_utc.utcoffset().total_seconds() != 0.0:
            raise ValueError("GpsPoint.timestamp_utc must be timezone-aware UTC.")
        if not math.isfinite(self.latitude) or not (-90.0 <= self.latitude <= 90.0):
            raise ValueError(f"latitude out of bounds [-90, 90]: {self.latitude}.")
        if not math.isfinite(self.longitude) or not (-180.0 <= self.longitude <= 180.0):
            raise ValueError(f"longitude out of bounds [-180, 180]: {self.longitude}.")
        if not self.is_synthetic:
            raise ValueError("MVP contract requires GpsPoint.is_synthetic=True.")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "seq_index": self.seq_index,
            "timestamp_utc": format_utc_iso(self.timestamp_utc),
            "latitude": float(self.latitude),
            "longitude": float(self.longitude),
            "is_synthetic": True,
        }


@dataclass(frozen=True)
class GpsTrack:
    """Validated chronologically sorted UTC GPS track."""

    points: List[GpsPoint]
    gps_source: str = "synthetic_csv"
    is_synthetic: bool = True

    def __post_init__(self) -> None:
        if self.gps_source not in GPS_SOURCES:
            raise ValueError(f"Unsupported gps_source '{self.gps_source}'.")
        if not self.is_synthetic:
            raise ValueError("MVP contract requires GpsTrack.is_synthetic=True.")
        if not self.points:
            raise ValueError("GpsTrack must contain at least one point.")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "gps_source": self.gps_source,
            "is_synthetic": True,
            "points": [pt.to_dict() for pt in self.points],
        }


@dataclass(frozen=True)
class GpsMatch:
    """Result of matching a frame UTC timestamp to a GPS track.

    When ``gps_match_status == "unmatched"``, ``latitude`` and ``longitude``
    are always ``None`` (never ``0.0, 0.0``).
    """

    latitude: Optional[float]
    longitude: Optional[float]
    gps_match_status: str
    is_synthetic_gps: bool = True

    def __post_init__(self) -> None:
        if self.gps_match_status not in GPS_MATCH_STATUSES:
            raise ValueError(f"Invalid gps_match_status '{self.gps_match_status}'.")
        if self.gps_match_status == "unmatched":
            if self.latitude is not None or self.longitude is not None:
                raise ValueError("Unmatched GPS must have latitude=None and longitude=None.")
        else:
            if self.latitude is None or self.longitude is None:
                raise ValueError(
                    f"GPS match status '{self.gps_match_status}' requires numeric lat/lon."
                )
            if not math.isfinite(self.latitude) or not (-90.0 <= self.latitude <= 90.0):
                raise ValueError(f"latitude out of bounds [-90, 90]: {self.latitude}.")
            if not math.isfinite(self.longitude) or not (-180.0 <= self.longitude <= 180.0):
                raise ValueError(f"longitude out of bounds [-180, 180]: {self.longitude}.")
        if not self.is_synthetic_gps:
            raise ValueError("MVP contract requires is_synthetic_gps=True.")


@dataclass(frozen=True)
class FrameContext:
    """Metadata passed alongside a frame image to a ``BaseDetector``."""

    frame_index: int
    frame_pts_sec: float
    timestamp_source: str
    frame_utc: datetime
    width_px: Optional[int] = None
    height_px: Optional[int] = None

    def __post_init__(self) -> None:
        if self.frame_index < 0:
            raise ValueError(f"frame_index must be >= 0, got {self.frame_index}.")
        if not math.isfinite(self.frame_pts_sec) or self.frame_pts_sec < 0.0:
            raise ValueError(f"frame_pts_sec must be finite and >= 0.0, got {self.frame_pts_sec}.")
        if self.timestamp_source not in TIMESTAMP_SOURCES:
            raise ValueError(f"Invalid timestamp_source '{self.timestamp_source}'.")


@dataclass(frozen=True)
class RawDetection:
    """Raw detector output for a single object in a frame."""

    waste_class: str
    confidence: float
    bbox: BoundingBox

    def __post_init__(self) -> None:
        if self.waste_class not in WASTE_CLASSES:
            raise ValueError(f"Invalid waste_class '{self.waste_class}'.")
        if not math.isfinite(self.confidence) or not (0.0 <= self.confidence <= 1.0):
            raise ValueError(f"confidence must be in [0.0, 1.0], got {self.confidence}.")


@dataclass(frozen=True)
class DetectionItem:
    """Contract-compliant detection item within ``DetectionRunResult``."""

    frame_index: int
    frame_pts_sec: float
    timestamp_source: str
    frame_utc: datetime
    waste_class: str
    confidence: float
    bbox: BoundingBox
    crop_storage_key: str
    latitude: Optional[float]
    longitude: Optional[float]
    gps_match_status: str
    is_synthetic_gps: bool = True

    def __post_init__(self) -> None:
        if self.frame_index < 0:
            raise ValueError(f"frame_index must be >= 0, got {self.frame_index}.")
        if not math.isfinite(self.frame_pts_sec) or self.frame_pts_sec < 0.0:
            raise ValueError(f"frame_pts_sec must be finite and >= 0.0, got {self.frame_pts_sec}.")
        if self.timestamp_source not in TIMESTAMP_SOURCES:
            raise ValueError(f"Invalid timestamp_source '{self.timestamp_source}'.")
        if self.waste_class not in WASTE_CLASSES:
            raise ValueError(f"Invalid waste_class '{self.waste_class}'.")
        if not math.isfinite(self.confidence) or not (0.0 <= self.confidence <= 1.0):
            raise ValueError(f"confidence must be in [0.0, 1.0], got {self.confidence}.")
        if self.gps_match_status not in GPS_MATCH_STATUSES:
            raise ValueError(f"Invalid gps_match_status '{self.gps_match_status}'.")
        if self.gps_match_status == "unmatched":
            if self.latitude is not None or self.longitude is not None:
                raise ValueError("Unmatched GPS must have latitude=None and longitude=None.")
        else:
            if self.latitude is None or self.longitude is None:
                raise ValueError(
                    f"GPS match status '{self.gps_match_status}' requires numeric lat/lon."
                )
        if not self.is_synthetic_gps:
            raise ValueError("MVP contract requires is_synthetic_gps=True.")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "frame_index": self.frame_index,
            "frame_pts_sec": float(self.frame_pts_sec),
            "timestamp_source": self.timestamp_source,
            "frame_utc": format_utc_iso(self.frame_utc),
            "waste_class": self.waste_class,
            "confidence": float(self.confidence),
            "bbox": self.bbox.to_dict(),
            "crop_storage_key": self.crop_storage_key,
            "latitude": None if self.latitude is None else float(self.latitude),
            "longitude": None if self.longitude is None else float(self.longitude),
            "gps_match_status": self.gps_match_status,
            "is_synthetic_gps": True,
        }


@dataclass(frozen=True)
class DetectionRunResult:
    """Top-level DTO returned by ``cv_pipeline.pipeline.run_pipeline``."""

    job_id: str
    detection_mode: str
    is_mock: bool
    model_name: str
    model_version: str
    policy_review_required: bool
    frames_sampled: int
    frames_unmatched_gps: int
    detections: List[DetectionItem]

    def __post_init__(self) -> None:
        if not self.job_id:
            raise ValueError("job_id must be non-empty.")
        if self.detection_mode not in DETECTION_MODES:
            raise ValueError(f"Invalid detection_mode '{self.detection_mode}'.")
        if self.detection_mode == "mock":
            if not self.is_mock:
                raise ValueError("mock mode requires is_mock=True.")
            if self.model_name != "mock-detector":
                raise ValueError("mock mode requires model_name='mock-detector'.")
        if self.detection_mode == "real":
            if self.is_mock:
                raise ValueError("real mode requires is_mock=False.")
            if not self.policy_review_required:
                raise ValueError("real mode requires policy_review_required=True.")
        if self.frames_sampled < 0:
            raise ValueError("frames_sampled must be >= 0.")
        if self.frames_unmatched_gps < 0:
            raise ValueError("frames_unmatched_gps must be >= 0.")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "job_id": self.job_id,
            "detection_mode": self.detection_mode,
            "is_mock": self.is_mock,
            "model_name": self.model_name,
            "model_version": self.model_version,
            "policy_review_required": self.policy_review_required,
            "frames_sampled": self.frames_sampled,
            "frames_unmatched_gps": self.frames_unmatched_gps,
            "detections": [item.to_dict() for item in self.detections],
        }
