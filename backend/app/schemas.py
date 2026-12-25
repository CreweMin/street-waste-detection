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


class BoundingBox(BaseModel):
    model_config = ConfigDict(extra="forbid")

    x1: float = Field(ge=0)
    y1: float = Field(ge=0)
    x2: float = Field(ge=0)
    y2: float = Field(ge=0)


class JobSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    video_id: str
    status: JobStatus
    detection_mode: DetectionMode
    is_mock: bool
    model_name: Optional[str]
    model_version: Optional[str]
    attempt_count: int = Field(ge=0)
    frames_sampled: int = Field(ge=0)
    frames_unmatched_gps: int = Field(ge=0)
    detections_found: int = Field(ge=0)
    error_code: Optional[str]
    error_message: Optional[str]
    created_at: str
    started_at: Optional[str]
    completed_at: Optional[str]


class JobDetail(JobSummary):
    gps_time_offset_sec: float
    sample_interval_sec: float = Field(gt=0)
    confidence_threshold: float = Field(ge=0.0, le=1.0)
    dedup_radius_meters: float = Field(gt=0)


class JobListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: List[JobSummary]


class JobRetryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    status: Literal["QUEUED"] = "QUEUED"
    attempt_count: int = Field(ge=0)
    message: str


class FrameDetectionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    job_id: str
    video_id: str
    cleanup_task_id: Optional[str]
    frame_index: int = Field(ge=0)
    frame_pts_sec: float = Field(ge=0)
    timestamp_source: TimestampSource
    frame_utc: str
    waste_class: WasteClass
    confidence: float = Field(ge=0.0, le=1.0)
    bbox: BoundingBox
    evidence_image_url: str
    video_url: str
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    gps_match_status: GpsMatchStatus
    is_synthetic_gps: Literal[True] = True
    detection_mode: DetectionMode
    is_mock: bool
    model_name: str
    model_version: str
    policy_review_required: bool


class FrameDetectionListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: List[FrameDetectionResponse]


class CleanupTaskResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    primary_class: WasteClass
    status: TaskStatus
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    is_synthetic_gps: Literal[True] = True
    detection_mode: DetectionMode
    is_mock: bool
    detection_count: int = Field(ge=1)
    representative_detection_id: Optional[str]
    evidence_image_url: Optional[str]
    notes: Optional[str]
    first_seen_utc: str
    last_seen_utc: str
    updated_at: str


class CleanupTaskDetailResponse(CleanupTaskResponse):
    detections: List[FrameDetectionResponse]


class CleanupTaskListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: List[CleanupTaskResponse]


class CleanupTaskUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Optional[TaskStatus] = None
    notes: Optional[str] = None
