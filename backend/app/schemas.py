"""Pydantic v2 response schemas matching contracts/openapi.yaml."""

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


DetectionMode = Literal["mock", "real"]
JobStatus = Literal["QUEUED", "PROCESSING", "COMPLETED", "FAILED"]
TaskStatus = Literal["OPEN", "IN_PROGRESS", "RESOLVED", "DISMISSED"]
WasteClass = Literal["plastic_bottle", "cardboard", "plastic_bag", "other_litter"]
GpsMatchStatus = Literal["exact", "interpolated", "unmatched"]
TimestampSource = Literal["pts", "fps_fallback"]


class ErrorDetailBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    details: Dict[str, Any] = Field(default_factory=dict)
    request_id: str


class ErrorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    error: ErrorDetailBody


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"] = "ok"
    database: Literal["sqlite"] = "sqlite"
    storage_ready: bool


class VideoUploadResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    video_id: str
    job_id: str
    status: Literal["QUEUED"] = "QUEUED"
    detection_mode: DetectionMode
    is_mock: bool
    gps_source: Literal["synthetic_csv"] = "synthetic_csv"
    is_synthetic_gps: Literal[True] = True
    gps_time_offset_sec: float
    video_start_utc: str


class VideoSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    original_filename: str
    duration_sec: Optional[float]
    video_start_utc: str
    gps_source: Literal["synthetic_csv"] = "synthetic_csv"
    is_synthetic_gps: Literal[True] = True
    gps_point_count: int = Field(ge=0)
    created_at: str


class VideoListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: List[VideoSummary]
