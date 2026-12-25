"""Job listing, detail, and safe retry endpoints."""

from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import UploadJob
from app.errors import RESOURCE_NOT_FOUND, AppError
from app.schemas import (
    JobDetail,
    JobListResponse,
    JobRetryResponse,
    JobStatus,
    JobSummary,
)
from app.services.jobs import prepare_job_for_retry
from app.services.runner import run_processing_job
from app.storage.local import LocalMediaStorage, validate_uuid4


router = APIRouter(tags=["jobs"])


def _to_job_summary(job: UploadJob) -> JobSummary:
    return JobSummary(
        id=job.id,
        video_id=job.video_id,
        status=job.status,  # type: ignore[arg-type]
        detection_mode=job.detection_mode,  # type: ignore[arg-type]
        is_mock=job.is_mock,
        model_name=job.model_name,
        model_version=job.model_version,
        attempt_count=job.attempt_count,
        frames_sampled=job.frames_sampled,
        frames_unmatched_gps=job.frames_unmatched_gps,
        detections_found=job.detections_found,
        error_code=job.error_code,
        error_message=job.error_message,
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
    )


def _to_job_detail(job: UploadJob) -> JobDetail:
    return JobDetail(
        **_to_job_summary(job).model_dump(),
        gps_time_offset_sec=job.gps_time_offset_sec,
        sample_interval_sec=job.sample_interval_sec,
        confidence_threshold=job.confidence_threshold,
        dedup_radius_meters=job.dedup_radius_meters,
    )


@router.get("/jobs", response_model=JobListResponse)
def list_jobs(
    request: Request,
    job_status: Optional[JobStatus] = Query(default=None, alias="status"),
) -> JobListResponse:
    """List upload processing jobs, optionally filtered by status."""
    session_factory = request.app.state.session_factory
    db: Session = session_factory()
    try:
        stmt = select(UploadJob).order_by(UploadJob.created_at.desc())
        if job_status is not None:
            stmt = stmt.where(UploadJob.status == job_status)
        jobs = db.execute(stmt).scalars().all()
        return JobListResponse(items=[_to_job_summary(job) for job in jobs])
    finally:
        db.close()


@router.get("/jobs/{job_id}", response_model=JobDetail)
def get_job(job_id: str, request: Request) -> JobDetail:
    """Return full detail for a single processing job."""
    safe_job_id = validate_uuid4(job_id, "job_id")
    session_factory = request.app.state.session_factory
    db: Session = session_factory()
    try:
        job = db.execute(
            select(UploadJob).where(UploadJob.id == safe_job_id)
        ).scalar_one_or_none()
        if job is None:
            raise AppError(
                status_code=404,
                code=RESOURCE_NOT_FOUND,
                message=f"Job '{safe_job_id}' not found.",
                details={"job_id": safe_job_id},
            )
        return _to_job_detail(job)
    finally:
        db.close()


@router.post(
    "/jobs/{job_id}/retry",
    response_model=JobRetryResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def retry_job(
    job_id: str,
    background_tasks: BackgroundTasks,
    request: Request,
) -> JobRetryResponse:
    """Safely re-queue a FAILED job after clearing stale detections and crops."""
    safe_job_id = validate_uuid4(job_id, "job_id")
    settings = request.app.state.settings
    session_factory = request.app.state.session_factory
    storage: LocalMediaStorage = request.app.state.storage
    db: Session = session_factory()
    try:
        job = prepare_job_for_retry(db, storage, safe_job_id)
        background_tasks.add_task(
            run_processing_job,
            job.id,
            session_factory,
            settings,
            storage,
        )
        return JobRetryResponse(
            id=job.id,
            status="QUEUED",
            attempt_count=job.attempt_count,
            message="Job re-queued for safe reprocessing.",
        )
    finally:
        db.close()
