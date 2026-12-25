"""Controlled media serving endpoints (no raw directory listing)."""

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import FrameDetection
from app.errors import RESOURCE_NOT_FOUND, AppError
from app.storage.local import LocalMediaStorage, validate_uuid4


router = APIRouter(tags=["media"])


@router.get("/media/crops/{detection_id}")
def get_crop_image(detection_id: str, request: Request) -> FileResponse:
    """Serve cropped detection evidence JPEG via DB lookup and traversal check."""
    safe_detection_id = validate_uuid4(detection_id, "detection_id")
    session_factory = request.app.state.session_factory
    storage: LocalMediaStorage = request.app.state.storage

    db: Session = session_factory()
    try:
        crop_key = db.execute(
            select(FrameDetection.crop_storage_key).where(
                FrameDetection.id == safe_detection_id
            )
        ).scalar_one_or_none()
    finally:
        db.close()

    if crop_key is None:
        raise AppError(
            status_code=404,
            code=RESOURCE_NOT_FOUND,
            message=f"Detection '{safe_detection_id}' not found.",
            details={"detection_id": safe_detection_id},
        )

    # Validates strict containment inside DATA_MEDIA_ROOT/crops/ (raises 400 INVALID_PATH).
    crop_path = storage.resolve_crop_path(crop_key)
    if not crop_path.is_file():
        raise AppError(
            status_code=404,
            code=RESOURCE_NOT_FOUND,
            message="Cropped evidence image file not found.",
            details={"detection_id": safe_detection_id},
        )

    return FileResponse(path=str(crop_path), media_type="image/jpeg")
