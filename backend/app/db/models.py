"""SQLAlchemy 2.0 ORM models matching docs/DATA_MODEL.md."""

from datetime import datetime, timezone
from typing import List, Optional
import uuid

from sqlalchemy import (
    Boolean,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utc_now_iso() -> str:
    """Return current UTC timestamp formatted as ISO 8601 with trailing Z."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def generate_uuid() -> str:
    """Generate a UUIDv4 string."""
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


class Video(Base):
    """Video metadata record (`videos` table)."""

    __tablename__ = "videos"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    original_filename: Mapped[str] = mapped_column(Text, nullable=False)
    storage_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    gps_storage_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    content_type: Mapped[str] = mapped_column(Text, nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_sec: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    width_px: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    height_px: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    reported_fps: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    video_start_utc: Mapped[str] = mapped_column(Text, nullable=False)
    video_start_source: Mapped[str] = mapped_column(Text, nullable=False)
    gps_source: Mapped[str] = mapped_column(Text, nullable=False, default="synthetic_csv")
    is_synthetic_gps: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[str] = mapped_column(Text, nullable=False, default=utc_now_iso)

    gps_points: Mapped[List["GpsPoint"]] = relationship(
        back_populates="video",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    upload_jobs: Mapped[List["UploadJob"]] = relationship(
        back_populates="video",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    frame_detections: Mapped[List["FrameDetection"]] = relationship(
        back_populates="video",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class GpsPoint(Base):
    """GPS track point record (`gps_points` table)."""

    __tablename__ = "gps_points"
    __table_args__ = (
        Index("ix_gps_points_video_timestamp", "video_id", "timestamp_utc"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    video_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("videos.id", ondelete="CASCADE"), nullable=False
    )
    seq_index: Mapped[int] = mapped_column(Integer, nullable=False)
    timestamp_utc: Mapped[str] = mapped_column(Text, nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    video: Mapped["Video"] = relationship(back_populates="gps_points")


class UploadJob(Base):
    """Upload & processing job record (`upload_jobs` table)."""

    __tablename__ = "upload_jobs"
    __table_args__ = (
        Index("ix_upload_jobs_status", "status"),
        Index("ix_upload_jobs_video_id", "video_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    video_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("videos.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, default="QUEUED")
    detection_mode: Mapped[str] = mapped_column(Text, nullable=False, default="mock")
    gps_time_offset_sec: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    sample_interval_sec: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    confidence_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.35)
    dedup_radius_meters: Mapped[float] = mapped_column(Float, nullable=False, default=10.0)
    model_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    model_version: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_mock: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    frames_sampled: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    frames_unmatched_gps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    detections_found: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_code: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(Text, nullable=False, default=utc_now_iso)
    started_at: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    completed_at: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_at: Mapped[str] = mapped_column(
        Text, nullable=False, default=utc_now_iso, onupdate=utc_now_iso
    )

    video: Mapped["Video"] = relationship(back_populates="upload_jobs")
    frame_detections: Mapped[List["FrameDetection"]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class CleanupTask(Base):
    """Candidate cleanup task record (`cleanup_tasks` table)."""

    __tablename__ = "cleanup_tasks"
    __table_args__ = (
        Index("ix_cleanup_tasks_status_class", "status", "primary_class"),
        Index("ix_cleanup_tasks_coords", "latitude", "longitude"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    primary_class: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="OPEN")
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    is_synthetic_gps: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_mock: Mapped[bool] = mapped_column(Boolean, nullable=False)
    detection_mode: Mapped[str] = mapped_column(Text, nullable=False)
    detection_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    representative_detection_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    first_seen_utc: Mapped[str] = mapped_column(Text, nullable=False)
    last_seen_utc: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(Text, nullable=False, default=utc_now_iso)
    updated_at: Mapped[str] = mapped_column(
        Text, nullable=False, default=utc_now_iso, onupdate=utc_now_iso
    )

    detections: Mapped[List["FrameDetection"]] = relationship(back_populates="cleanup_task")


class FrameDetection(Base):
    """Individual frame detection record (`frame_detections` table)."""

    __tablename__ = "frame_detections"
    __table_args__ = (
        Index("ix_frame_detections_job_id", "job_id"),
        Index("ix_frame_detections_task_id", "cleanup_task_id"),
        Index("ix_frame_detections_class_mode", "waste_class", "detection_mode"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    job_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("upload_jobs.id", ondelete="CASCADE"), nullable=False
    )
    video_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("videos.id", ondelete="CASCADE"), nullable=False
    )
    cleanup_task_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("cleanup_tasks.id", ondelete="SET NULL"), nullable=True
    )
    frame_index: Mapped[int] = mapped_column(Integer, nullable=False)
    frame_pts_sec: Mapped[float] = mapped_column(Float, nullable=False)
    timestamp_source: Mapped[str] = mapped_column(Text, nullable=False)
    frame_utc: Mapped[str] = mapped_column(Text, nullable=False)
    waste_class: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    bbox_x1: Mapped[float] = mapped_column(Float, nullable=False)
    bbox_y1: Mapped[float] = mapped_column(Float, nullable=False)
    bbox_x2: Mapped[float] = mapped_column(Float, nullable=False)
    bbox_y2: Mapped[float] = mapped_column(Float, nullable=False)
    crop_storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    latitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    longitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    gps_match_status: Mapped[str] = mapped_column(Text, nullable=False)
    is_synthetic_gps: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    detection_mode: Mapped[str] = mapped_column(Text, nullable=False)
    is_mock: Mapped[bool] = mapped_column(Boolean, nullable=False)
    model_name: Mapped[str] = mapped_column(Text, nullable=False)
    model_version: Mapped[str] = mapped_column(Text, nullable=False)
    policy_review_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    created_at: Mapped[str] = mapped_column(Text, nullable=False, default=utc_now_iso)

    job: Mapped["UploadJob"] = relationship(back_populates="frame_detections")
    video: Mapped["Video"] = relationship(back_populates="frame_detections")
    cleanup_task: Mapped[Optional["CleanupTask"]] = relationship(
        back_populates="detections"
    )
