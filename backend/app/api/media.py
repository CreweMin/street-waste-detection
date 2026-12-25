"""Controlled media serving endpoints (no raw directory listing)."""

from typing import Iterator

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import FrameDetection, Video
from app.errors import RESOURCE_NOT_FOUND, AppError
from app.storage.local import LocalMediaStorage, validate_uuid4


router = APIRouter(tags=["media"])

_VIDEO_CHUNK_SIZE = 1024 * 256  # 256 KiB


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


def _iter_file_range(path: str, start: int, end: int) -> Iterator[bytes]:
    remaining = end - start + 1
    with open(path, "rb") as fh:
        fh.seek(start)
        while remaining > 0:
            chunk = fh.read(min(_VIDEO_CHUNK_SIZE, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk


@router.get("/media/videos/{video_id}")
def get_video_stream(video_id: str, request: Request):
    """Serve source MP4 video via controlled DB lookup with HTTP Range support."""
    safe_video_id = validate_uuid4(video_id, "video_id")
    session_factory = request.app.state.session_factory
    storage: LocalMediaStorage = request.app.state.storage

    db: Session = session_factory()
    try:
        video_key = db.execute(
            select(Video.storage_key).where(Video.id == safe_video_id)
        ).scalar_one_or_none()
    finally:
        db.close()

    if video_key is None:
        raise AppError(
            status_code=404,
            code=RESOURCE_NOT_FOUND,
            message=f"Video '{safe_video_id}' not found.",
            details={"video_id": safe_video_id},
        )

    video_path = storage.resolve_video_path(video_key)
    if not video_path.is_file():
        raise AppError(
            status_code=404,
            code=RESOURCE_NOT_FOUND,
            message="Source video file not found.",
            details={"video_id": safe_video_id},
        )

    file_size = video_path.stat().st_size
    range_header = request.headers.get("range")
    if not range_header or not range_header.startswith("bytes="):
        return FileResponse(
            path=str(video_path),
            media_type="video/mp4",
            headers={"Accept-Ranges": "bytes"},
        )

    try:
        spec = range_header.replace("bytes=", "", 1).split(",", 1)[0].strip()
        start_str, end_str = spec.split("-", 1)
        if start_str == "" and end_str != "":
            suffix = int(end_str)
            start = max(0, file_size - suffix)
            end = file_size - 1
        else:
            start = int(start_str) if start_str else 0
            end = int(end_str) if end_str else file_size - 1
    except ValueError:
        return FileResponse(
            path=str(video_path),
            media_type="video/mp4",
            headers={"Accept-Ranges": "bytes"},
        )

    if start >= file_size or end < start:
        return StreamingResponse(
            iter(()),
            status_code=416,
            headers={"Content-Range": f"bytes */{file_size}"},
        )

    end = min(end, file_size - 1)
    content_length = end - start + 1
    return StreamingResponse(
        _iter_file_range(str(video_path), start, end),
        status_code=206,
        media_type="video/mp4",
        headers={
            "Accept-Ranges": "bytes",
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Content-Length": str(content_length),
        },
    )
