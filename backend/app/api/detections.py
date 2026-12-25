"""Frame detection listing endpoint."""

from typing import Optional

from fastapi import APIRouter, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import FrameDetection
from app.schemas import (
    BoundingBox,
    DetectionMode,
    FrameDetectionListResponse,
    FrameDetectionResponse,
    WasteClass,
)
from app.storage.local import validate_uuid4


router = APIRouter(tags=["detections"])


def to_detection_response(det: FrameDetection) -> FrameDetectionResponse:
    """Map a FrameDetection ORM row to its API response schema."""
    return FrameDetectionResponse(
        id=det.id,
        job_id=det.job_id,
        video_id=det.video_id,
        cleanup_task_id=det.cleanup_task_id,
        frame_index=det.frame_index,
        frame_pts_sec=det.frame_pts_sec,
        timestamp_source=det.timestamp_source,  # type: ignore[arg-type]
        frame_utc=det.frame_utc,
        waste_class=det.waste_class,  # type: ignore[arg-type]
        confidence=det.confidence,
        bbox=BoundingBox(
            x1=det.bbox_x1,
            y1=det.bbox_y1,
            x2=det.bbox_x2,
            y2=det.bbox_y2,
        ),
        evidence_image_url=f"/api/media/crops/{det.id}",
        video_url=f"/api/media/videos/{det.video_id}",
        latitude=det.latitude,
        longitude=det.longitude,
        gps_match_status=det.gps_match_status,  # type: ignore[arg-type]
        is_synthetic_gps=True,
        detection_mode=det.detection_mode,  # type: ignore[arg-type]
        is_mock=det.is_mock,
        model_name=det.model_name,
        model_version=det.model_version,
        policy_review_required=det.policy_review_required,
    )


@router.get("/detections", response_model=FrameDetectionListResponse)
def list_detections(
    request: Request,
    job_id: Optional[str] = Query(default=None),
    task_id: Optional[str] = Query(default=None),
    waste_class: Optional[WasteClass] = Query(default=None),
    detection_mode: Optional[DetectionMode] = Query(default=None),
) -> FrameDetectionListResponse:
    """List frame detections with optional filters."""
    safe_job_id = validate_uuid4(job_id, "job_id") if job_id is not None else None
    safe_task_id = validate_uuid4(task_id, "task_id") if task_id is not None else None

    session_factory = request.app.state.session_factory
    db: Session = session_factory()
    try:
        stmt = select(FrameDetection).order_by(
            FrameDetection.frame_utc.asc(), FrameDetection.frame_index.asc()
        )
        if safe_job_id is not None:
            stmt = stmt.where(FrameDetection.job_id == safe_job_id)
        if safe_task_id is not None:
            stmt = stmt.where(FrameDetection.cleanup_task_id == safe_task_id)
        if waste_class is not None:
            stmt = stmt.where(FrameDetection.waste_class == waste_class)
        if detection_mode is not None:
            stmt = stmt.where(FrameDetection.detection_mode == detection_mode)

        rows = db.execute(stmt).scalars().all()
        return FrameDetectionListResponse(
            items=[to_detection_response(det) for det in rows]
        )
    finally:
        db.close()
