"""Cleanup task list, detail, and validated lifecycle update endpoints."""

from typing import Optional

from fastapi import APIRouter, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.detections import to_detection_response
from app.db.models import CleanupTask, FrameDetection
from app.errors import RESOURCE_NOT_FOUND, AppError
from app.schemas import (
    CleanupTaskDetailResponse,
    CleanupTaskListResponse,
    CleanupTaskResponse,
    CleanupTaskUpdateRequest,
    DetectionMode,
    TaskStatus,
    WasteClass,
)
from app.services.tasks import apply_task_update, parse_bbox_param
from app.storage.local import validate_uuid4


router = APIRouter(tags=["tasks"])


def _to_task_response(task: CleanupTask) -> CleanupTaskResponse:
    evidence_url = (
        f"/api/media/crops/{task.representative_detection_id}"
        if task.representative_detection_id
        else None
    )
    return CleanupTaskResponse(
        id=task.id,
        primary_class=task.primary_class,  # type: ignore[arg-type]
        status=task.status,  # type: ignore[arg-type]
        latitude=task.latitude,
        longitude=task.longitude,
        is_synthetic_gps=True,
        detection_mode=task.detection_mode,  # type: ignore[arg-type]
        is_mock=task.is_mock,
        detection_count=task.detection_count,
        representative_detection_id=task.representative_detection_id,
        evidence_image_url=evidence_url,
        notes=task.notes,
        first_seen_utc=task.first_seen_utc,
        last_seen_utc=task.last_seen_utc,
        updated_at=task.updated_at,
    )


@router.get("/tasks", response_model=CleanupTaskListResponse)
def list_tasks(
    request: Request,
    task_status: Optional[TaskStatus] = Query(default=None, alias="status"),
    waste_class: Optional[WasteClass] = Query(default=None),
    detection_mode: Optional[DetectionMode] = Query(default=None),
    bbox: Optional[str] = Query(default=None),
    from_utc: Optional[str] = Query(default=None),
    to_utc: Optional[str] = Query(default=None),
) -> CleanupTaskListResponse:
    """List cleanup tasks for map and list views with optional filtering."""
    parsed_bbox = parse_bbox_param(bbox) if bbox is not None else None

    session_factory = request.app.state.session_factory
    db: Session = session_factory()
    try:
        stmt = select(CleanupTask).order_by(CleanupTask.updated_at.desc())
        if task_status is not None:
            stmt = stmt.where(CleanupTask.status == task_status)
        if waste_class is not None:
            stmt = stmt.where(CleanupTask.primary_class == waste_class)
        if detection_mode is not None:
            stmt = stmt.where(CleanupTask.detection_mode == detection_mode)
        if from_utc is not None:
            stmt = stmt.where(CleanupTask.last_seen_utc >= from_utc)
        if to_utc is not None:
            stmt = stmt.where(CleanupTask.last_seen_utc <= to_utc)
        if parsed_bbox is not None:
            min_lon, min_lat, max_lon, max_lat = parsed_bbox
            stmt = stmt.where(
                CleanupTask.longitude >= min_lon,
                CleanupTask.longitude <= max_lon,
                CleanupTask.latitude >= min_lat,
                CleanupTask.latitude <= max_lat,
            )

        tasks = db.execute(stmt).scalars().all()
        return CleanupTaskListResponse(items=[_to_task_response(task) for task in tasks])
    finally:
        db.close()


@router.get("/tasks/{task_id}", response_model=CleanupTaskDetailResponse)
def get_task(task_id: str, request: Request) -> CleanupTaskDetailResponse:
    """Get cleanup task detail together with linked frame detections."""
    safe_task_id = validate_uuid4(task_id, "task_id")
    session_factory = request.app.state.session_factory
    db: Session = session_factory()
    try:
        task = db.execute(
            select(CleanupTask).where(CleanupTask.id == safe_task_id)
        ).scalar_one_or_none()
        if task is None:
            raise AppError(
                status_code=404,
                code=RESOURCE_NOT_FOUND,
                message=f"Cleanup task '{safe_task_id}' not found.",
                details={"task_id": safe_task_id},
            )
        detections = (
            db.execute(
                select(FrameDetection)
                .where(FrameDetection.cleanup_task_id == safe_task_id)
                .order_by(FrameDetection.frame_utc.asc(), FrameDetection.frame_index.asc())
            )
            .scalars()
            .all()
        )
        return CleanupTaskDetailResponse(
            **_to_task_response(task).model_dump(),
            detections=[to_detection_response(det) for det in detections],
        )
    finally:
        db.close()


@router.patch("/tasks/{task_id}", response_model=CleanupTaskResponse)
def update_task(
    task_id: str,
    payload: CleanupTaskUpdateRequest,
    request: Request,
) -> CleanupTaskResponse:
    """Update a cleanup task's status (validated transition) and/or notes."""
    safe_task_id = validate_uuid4(task_id, "task_id")
    session_factory = request.app.state.session_factory
    db: Session = session_factory()
    try:
        task = db.execute(
            select(CleanupTask).where(CleanupTask.id == safe_task_id)
        ).scalar_one_or_none()
        if task is None:
            raise AppError(
                status_code=404,
                code=RESOURCE_NOT_FOUND,
                message=f"Cleanup task '{safe_task_id}' not found.",
                details={"task_id": safe_task_id},
            )

        notes_provided = "notes" in payload.model_fields_set
        apply_task_update(
            task,
            new_status=payload.status,
            notes_provided=notes_provided,
            notes=payload.notes,
        )
        db.commit()
        db.refresh(task)
        return _to_task_response(task)
    except AppError:
        db.rollback()
        raise
    finally:
        db.close()
