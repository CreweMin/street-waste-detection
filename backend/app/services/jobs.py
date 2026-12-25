"""Persistent job state machine, startup recovery, and safe retry service."""

from datetime import datetime, timezone
from typing import Any, Dict, FrozenSet, List, Tuple

from app.errors import (
    INVALID_JOB_STATE,
    PROCESS_RESTARTED,
    RESOURCE_NOT_FOUND,
    AppError,
)


# Canonical transitions matching contracts/taxonomy.json
JOB_TRANSITIONS: Dict[str, FrozenSet[str]] = {
    "QUEUED": frozenset({"PROCESSING", "FAILED"}),
    "PROCESSING": frozenset({"COMPLETED", "FAILED"}),
    "COMPLETED": frozenset(),
    "FAILED": frozenset({"QUEUED"}),
}

VALID_JOB_STATUSES: FrozenSet[str] = frozenset(JOB_TRANSITIONS.keys())
INTERRUPTED_JOB_STATUSES: Tuple[str, ...] = ("PROCESSING", "QUEUED")
PROCESS_RESTARTED_MESSAGE = (
    "Server restarted while job was running. Retry to reprocess."
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def validate_job_status(status: str) -> str:
    """Validate that `status` is a canonical JobStatus value."""
    if status not in VALID_JOB_STATUSES:
        raise AppError(
            status_code=400,
            code=INVALID_JOB_STATE,
            message=(
                f"Invalid job status '{status}'. "
                f"Allowed values: {', '.join(sorted(VALID_JOB_STATUSES))}."
            ),
            details={"status": status},
        )
    return status


def validate_job_transition(current_status: str, target_status: str) -> None:
    """Validate a job lifecycle transition against contracts/taxonomy.json rules."""
    allowed = JOB_TRANSITIONS.get(current_status)
    if allowed is None:
        raise AppError(
            status_code=409,
            code=INVALID_JOB_STATE,
            message=f"Unknown current job status '{current_status}'.",
            details={"current_status": current_status, "target_status": target_status},
        )
    if target_status not in allowed:
        raise AppError(
            status_code=409,
            code=INVALID_JOB_STATE,
            message=(
                f"Invalid job state transition: '{current_status}' -> '{target_status}'."
            ),
            details={
                "current_status": current_status,
                "target_status": target_status,
                "allowed_transitions": sorted(allowed),
            },
        )


def recover_interrupted_jobs(session: Any) -> int:
    """Mark any in-flight PROCESSING or QUEUED jobs as FAILED(PROCESS_RESTARTED) on startup."""
    from sqlalchemy import select
    from app.db.models import UploadJob

    interrupted = (
        session.execute(
            select(UploadJob).where(UploadJob.status.in_(INTERRUPTED_JOB_STATUSES))
        )
        .scalars()
        .all()
    )
    if not interrupted:
        return 0

    now = _utc_now_iso()
    for job in interrupted:
        validate_job_transition(job.status, "FAILED")
        job.status = "FAILED"
        job.error_code = PROCESS_RESTARTED
        job.error_message = PROCESS_RESTARTED_MESSAGE
        job.completed_at = now
        job.updated_at = now

    session.commit()
    return len(interrupted)


def prepare_job_for_retry(
    session: Any,
    storage: Any,
    job_id: str,
) -> Any:
    """Safely reset a FAILED job to QUEUED after removing stale detections and crops.

    Raises:
        AppError(404, RESOURCE_NOT_FOUND): If the job does not exist.
        AppError(409, INVALID_JOB_STATE): If the job is not currently FAILED.
    """
    from sqlalchemy import select
    from app.db.models import FrameDetection, UploadJob

    job = session.execute(
        select(UploadJob).where(UploadJob.id == job_id)
    ).scalar_one_or_none()
    if job is None:
        raise AppError(
            status_code=404,
            code=RESOURCE_NOT_FOUND,
            message=f"Job '{job_id}' not found.",
            details={"job_id": job_id},
        )

    validate_job_transition(job.status, "QUEUED")

    stale_detections = (
        session.execute(
            select(FrameDetection).where(FrameDetection.job_id == job_id)
        )
        .scalars()
        .all()
    )
    crop_keys: List[str] = [det.crop_storage_key for det in stale_detections]

    for det in stale_detections:
        session.delete(det)

    now = _utc_now_iso()
    job.status = "QUEUED"
    job.error_code = None
    job.error_message = None
    job.started_at = None
    job.completed_at = None
    job.frames_sampled = 0
    job.frames_unmatched_gps = 0
    job.detections_found = 0
    job.updated_at = now
    # Preserve attempt_count history as specified in docs/ARCHITECTURE.md.

    session.commit()

    # Best-effort file cleanup only after DB transaction succeeds.
    if crop_keys:
        storage.cleanup_keys(crop_keys)

    return job
