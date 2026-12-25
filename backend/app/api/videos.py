"""Video upload and listing endpoints."""

from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, File, Form, Request, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import GpsPoint, UploadJob, Video, generate_uuid
from app.errors import FILE_TOO_LARGE, INTERNAL_ERROR, AppError
from app.schemas import VideoListResponse, VideoSummary, VideoUploadResponse
from app.services.runner import run_processing_job
from app.services.validation import (
    sanitize_original_filename,
    validate_and_parse_gps_csv,
    validate_gps_csv_file,
    validate_upload_params,
    validate_video_file,
    validate_video_start_utc,
)
from app.storage.local import LocalMediaStorage


router = APIRouter(tags=["videos"])


async def _read_bounded_upload(upload: UploadFile, max_bytes: int, label: str) -> bytes:
    """Read an upload up to `max_bytes + 1` to fail fast on oversized files."""
    chunks: List[bytes] = []
    total = 0
    chunk_size = 1024 * 1024  # 1 MiB
    while True:
        chunk = await upload.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise AppError(
                status_code=413,
                code=FILE_TOO_LARGE,
                message=f"{label} exceeds maximum allowed size of {max_bytes} bytes.",
                details={"max_bytes": max_bytes, "limit_field": label},
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.post(
    "/videos",
    response_model=VideoUploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_video(
    request: Request,
    background_tasks: BackgroundTasks,
    video: UploadFile = File(...),
    gps_csv: UploadFile = File(...),
    video_start_utc: Optional[str] = Form(default=None),
    detection_mode: Optional[str] = Form(default=None),
    gps_time_offset_sec: Optional[float] = Form(default=None),
    sample_interval_sec: Optional[float] = Form(default=None),
    confidence_threshold: Optional[float] = Form(default=None),
) -> VideoUploadResponse:
    """Validate MP4 + synthetic GPS CSV, store via UUID keys, and queue job atomically."""
    settings: Settings = request.app.state.settings
    storage: LocalMediaStorage = request.app.state.storage
    session_factory = request.app.state.session_factory

    effective_mode = detection_mode if detection_mode is not None else settings.default_detection_mode
    effective_offset = (
        gps_time_offset_sec
        if gps_time_offset_sec is not None
        else settings.default_gps_time_offset_sec
    )
    effective_interval = (
        sample_interval_sec
        if sample_interval_sec is not None
        else settings.default_sample_interval_sec
    )
    effective_conf = (
        confidence_threshold
        if confidence_threshold is not None
        else settings.default_confidence_threshold
    )

    mode, interval_sec, conf_threshold = validate_upload_params(
        effective_mode, effective_interval, effective_conf
    )
    _start_dt, normalized_start_utc, start_source = validate_video_start_utc(video_start_utc)

    # Pre-validate file extensions before reading full contents.
    video_bytes = await _read_bounded_upload(
        video, settings.max_video_upload_bytes, "Video file"
    )
    validated_mime = validate_video_file(
        filename=video.filename,
        size_bytes=len(video_bytes),
        max_bytes=settings.max_video_upload_bytes,
        content_type=video.content_type,
    )

    csv_bytes = await _read_bounded_upload(
        gps_csv, settings.max_gps_csv_upload_bytes, "GPS CSV file"
    )
    validate_gps_csv_file(
        filename=gps_csv.filename,
        size_bytes=len(csv_bytes),
        max_bytes=settings.max_gps_csv_upload_bytes,
    )
    gps_points = validate_and_parse_gps_csv(
        csv_bytes, max_bytes=settings.max_gps_csv_upload_bytes
    )

    video_id = generate_uuid()
    job_id = generate_uuid()
    original_filename = sanitize_original_filename(video.filename)
    saved_keys: List[str] = []

    try:
        video_key = storage.save_video(video_id, video_bytes)
        saved_keys.append(video_key)
        gps_key = storage.save_gps_csv(video_id, csv_bytes)
        saved_keys.append(gps_key)

        db: Session = session_factory()
        try:
            video_row = Video(
                id=video_id,
                original_filename=original_filename,
                storage_key=video_key,
                gps_storage_key=gps_key,
                content_type=validated_mime,
                file_size_bytes=len(video_bytes),
                video_start_utc=normalized_start_utc,
                video_start_source=start_source,
                gps_source="synthetic_csv",
                is_synthetic_gps=True,
            )
            db.add(video_row)

            for pt in gps_points:
                db.add(
                    GpsPoint(
                        video_id=video_id,
                        seq_index=pt.seq_index,
                        timestamp_utc=pt.timestamp_utc,
                        latitude=pt.latitude,
                        longitude=pt.longitude,
                        is_synthetic=pt.is_synthetic,
                    )
                )

            job_row = UploadJob(
                id=job_id,
                video_id=video_id,
                status="QUEUED",
                detection_mode=mode,
                gps_time_offset_sec=float(effective_offset),
                sample_interval_sec=interval_sec,
                confidence_threshold=conf_threshold,
                dedup_radius_meters=settings.default_dedup_radius_meters,
                is_mock=(mode == "mock"),
                attempt_count=0,
                frames_sampled=0,
                frames_unmatched_gps=0,
                detections_found=0,
            )
            db.add(job_row)
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except AppError:
        storage.cleanup_keys(saved_keys)
        raise
    except Exception as exc:
        storage.cleanup_keys(saved_keys)
        raise AppError(
            status_code=500,
            code=INTERNAL_ERROR,
            message="Failed to persist uploaded video and job metadata.",
        ) from exc

    background_tasks.add_task(
        run_processing_job,
        job_id,
        session_factory,
        settings,
        storage,
    )

    return VideoUploadResponse(
        video_id=video_id,
        job_id=job_id,
        status="QUEUED",
        detection_mode=mode,  # type: ignore[arg-type]
        is_mock=(mode == "mock"),
        gps_source="synthetic_csv",
        is_synthetic_gps=True,
        gps_time_offset_sec=float(effective_offset),
        video_start_utc=normalized_start_utc,
    )


@router.get("/videos", response_model=VideoListResponse)
def list_videos(request: Request) -> VideoListResponse:
    """List uploaded videos with their GPS point counts."""
    session_factory = request.app.state.session_factory
    db: Session = session_factory()
    try:
        stmt = (
            select(
                Video,
                func.count(GpsPoint.id).label("gps_point_count"),
            )
            .outerjoin(GpsPoint, GpsPoint.video_id == Video.id)
            .group_by(Video.id)
            .order_by(Video.created_at.desc())
        )
        rows = db.execute(stmt).all()
        items = [
            VideoSummary(
                id=video.id,
                original_filename=video.original_filename,
                duration_sec=video.duration_sec,
                video_start_utc=video.video_start_utc,
                gps_source="synthetic_csv",
                is_synthetic_gps=True,
                gps_point_count=int(gps_point_count),
                created_at=video.created_at,
            )
            for video, gps_point_count in rows
        ]
        return VideoListResponse(items=items)
    finally:
        db.close()
