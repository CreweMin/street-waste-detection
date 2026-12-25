"""Background job runner connecting FastAPI/SQLite to pure-Python cv_pipeline."""

from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional
import uuid

from app.config import Settings
from app.errors import (
    GPS_TIMELINE_MISMATCH,
    INTERNAL_ERROR,
    INVALID_GPS_CSV,
    AppError,
)
from app.services.grouping import assign_cleanup_task
from app.services.jobs import validate_job_transition
from app.services.tasks import ACTIVE_TASK_STATUSES_FOR_DEDUP
from app.storage.local import LocalMediaStorage


# Minimal valid 1x1 white JPEG fallback used only when frame image encoding is unavailable.
_FALLBACK_JPEG_BYTES = bytes.fromhex(
    "ffd8ffe000104a46494600010101004800480000ffdb004300030202030202030303030403030405"
    "0805050404050a070706080c0a0c0c0b0a0b0b0d0e12100d0e110e0b0b1016101113141515150c0f"
    "171816141812141514ffdb00430103040405040509050509140d0b0d141414141414141414141414"
    "1414141414141414141414141414141414141414141414141414141414141414141414141414ffc0"
    "0011080001000103012200021101031101ffc4001f00000105010101010101000000000000000001"
    "02030405060708090a0bffc400b5100002010303020403050504040000017d010203000411051221"
    "31410613516107227114328191a1082342b1c11552d1f02433627282090a161718191a2526272829"
    "2a3435363738393a434445464748494a535455565758595a636465666768696a737475767778797a"
    "838485868788898a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6"
    "c7c8c9cad2d3d4d5d6d7d8d9dae1e2e3e4e5e6e7e8e9eaf1f2f3f4f5f6f7f8f9faffda000c030100"
    "02110311003f00fdfca28a2b00ffd9"
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _ensure_repo_root_on_path() -> None:
    """Ensure the repository root is importable so `cv_pipeline` can be imported."""
    repo_root = str(Path(__file__).resolve().parents[3])
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)


def _encode_crop_jpeg(frame_image: Any, bbox: Any) -> bytes:
    """Crop and JPEG-encode a detection region using OpenCV if available."""
    if frame_image is None:
        return _FALLBACK_JPEG_BYTES
    try:
        import cv2  # type: ignore[import-not-found]

        height, width = frame_image.shape[:2]
        x1 = max(0, min(width - 1, int(round(bbox.x1))))
        y1 = max(0, min(height - 1, int(round(bbox.y1))))
        x2 = max(x1 + 1, min(width, int(round(bbox.x2))))
        y2 = max(y1 + 1, min(height, int(round(bbox.y2))))
        crop = frame_image[y1:y2, x1:x2]
        ok, encoded = cv2.imencode(".jpg", crop)
        if ok:
            return encoded.tobytes()
    except Exception:
        pass
    return _FALLBACK_JPEG_BYTES


def _build_detector(detection_mode: str) -> Any:
    """Instantiate the configured detector without ever silently falling back."""
    _ensure_repo_root_on_path()
    from cv_pipeline import MockDetector

    if detection_mode == "mock":
        return MockDetector()
    if detection_mode == "real":
        raise AppError(
            status_code=500,
            code=INTERNAL_ERROR,
            message=(
                "Real YOLO detector mode is not yet wired into the backend runner "
                "(M5 integration pending). Refusing to fall back to mock mode."
            ),
            details={"detection_mode": detection_mode},
        )
    raise AppError(
        status_code=400,
        code=INTERNAL_ERROR,
        message=f"Unsupported detection_mode '{detection_mode}'.",
        details={"detection_mode": detection_mode},
    )


def _map_exception_to_error(exc: Exception) -> tuple:
    """Map pipeline/runtime exceptions to `(error_code, error_message)`."""
    if isinstance(exc, AppError):
        return exc.code, exc.message

    _ensure_repo_root_on_path()
    from cv_pipeline import GpsTimelineMismatchError, InvalidGpsCsvError

    if isinstance(exc, GpsTimelineMismatchError):
        return GPS_TIMELINE_MISMATCH, str(exc)
    if isinstance(exc, InvalidGpsCsvError):
        return INVALID_GPS_CSV, str(exc)
    return INTERNAL_ERROR, str(exc) or "Unexpected processing error."


def _mark_job_failed(
    session_factory: Any,
    job_id: str,
    error_code: str,
    error_message: str,
) -> None:
    """Persist FAILED status and diagnostic details in a clean transaction."""
    from sqlalchemy import select
    from app.db.models import UploadJob

    db = session_factory()
    try:
        job = db.execute(
            select(UploadJob).where(UploadJob.id == job_id)
        ).scalar_one_or_none()
        if job is None:
            return
        if job.status in ("QUEUED", "PROCESSING"):
            job.status = "FAILED"
        job.error_code = error_code
        job.error_message = error_message[:1000]
        now = _utc_now_iso()
        job.completed_at = now
        job.updated_at = now
        db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


def run_processing_job(
    job_id: str,
    session_factory: Any,
    settings: Settings,
    storage: LocalMediaStorage,
) -> None:
    """Execute the CV pipeline for a QUEUED job and persist detections + candidate tasks."""
    from sqlalchemy import select
    from app.db.models import CleanupTask, FrameDetection, UploadJob, Video

    # Phase 1: Atomically claim QUEUED -> PROCESSING
    db = session_factory()
    try:
        job = db.execute(
            select(UploadJob).where(UploadJob.id == job_id)
        ).scalar_one_or_none()
        if job is None or job.status != "QUEUED":
            return
        validate_job_transition(job.status, "PROCESSING")

        video = db.execute(
            select(Video).where(Video.id == job.video_id)
        ).scalar_one_or_none()
        if video is None:
            job.status = "FAILED"
            job.error_code = INTERNAL_ERROR
            job.error_message = f"Associated video '{job.video_id}' not found."
            now = _utc_now_iso()
            job.completed_at = now
            job.updated_at = now
            db.commit()
            return

        now = _utc_now_iso()
        job.status = "PROCESSING"
        job.attempt_count += 1
        job.started_at = now
        job.updated_at = now
        job.error_code = None
        job.error_message = None

        video_id = video.id
        video_storage_key = video.storage_key
        gps_storage_key = video.gps_storage_key
        video_start_utc_str = video.video_start_utc
        detection_mode = job.detection_mode
        gps_time_offset_sec = job.gps_time_offset_sec
        sample_interval_sec = job.sample_interval_sec
        confidence_threshold = job.confidence_threshold
        dedup_radius_meters = job.dedup_radius_meters
        db.commit()
    except Exception as exc:
        db.rollback()
        code, msg = _map_exception_to_error(exc)
        _mark_job_failed(session_factory, job_id, code, msg)
        return
    finally:
        db.close()

    # Phase 2: Run pure-Python cv_pipeline (no DB access inside CV module)
    created_crop_keys: List[str] = []
    det_id_by_crop_key: Dict[str, str] = {}
    try:
        _ensure_repo_root_on_path()
        from cv_pipeline import load_gps_csv, parse_utc_iso, run_pipeline

        video_path = storage.resolve_path(video_storage_key, allowed_subdir="videos")
        gps_path = storage.resolve_path(gps_storage_key, allowed_subdir="gps")
        gps_track = load_gps_csv(gps_path)
        video_start_dt = parse_utc_iso(video_start_utc_str)
        detector = _build_detector(detection_mode)

        def _crop_writer(
            _job_id: str,
            detection_id: str,
            frame_image: Any,
            bbox: Any,
            _waste_class: str,
        ) -> str:
            jpeg_bytes = _encode_crop_jpeg(frame_image, bbox)
            crop_key = storage.save_crop(job_id, detection_id, jpeg_bytes)
            created_crop_keys.append(crop_key)
            det_id_by_crop_key[crop_key] = detection_id
            return crop_key

        run_result = run_pipeline(
            job_id=job_id,
            detector=detector,
            gps_track=gps_track,
            video_start_utc=video_start_dt,
            video_path=video_path,
            gps_time_offset_sec=gps_time_offset_sec,
            sample_interval_sec=sample_interval_sec,
            confidence_threshold=confidence_threshold,
            max_gps_gap_sec=settings.max_gps_gap_sec,
            crop_writer=_crop_writer,
            id_factory=lambda: str(uuid.uuid4()),
        )
    except Exception as exc:
        storage.cleanup_keys(created_crop_keys)
        code, msg = _map_exception_to_error(exc)
        _mark_job_failed(session_factory, job_id, code, msg)
        return

    # Phase 3: Persist detections, assign candidate tasks, complete job atomically
    db = session_factory()
    try:
        job = db.execute(
            select(UploadJob).where(UploadJob.id == job_id)
        ).scalar_one_or_none()
        if job is None:
            storage.cleanup_keys(created_crop_keys)
            return

        active_tasks: List[CleanupTask] = list(
            db.execute(
                select(CleanupTask).where(
                    CleanupTask.status.in_(tuple(ACTIVE_TASK_STATUSES_FOR_DEDUP)),
                    CleanupTask.detection_mode == run_result.detection_mode,
                    CleanupTask.is_mock == run_result.is_mock,
                )
            )
            .scalars()
            .all()
        )
        # Seed known representative confidences for accurate best-evidence selection
        rep_ids = [
            t.representative_detection_id
            for t in active_tasks
            if t.representative_detection_id
        ]
        confidence_by_det_id: Dict[str, float] = {}
        if rep_ids:
            rep_rows = db.execute(
                select(FrameDetection.id, FrameDetection.confidence).where(
                    FrameDetection.id.in_(rep_ids)
                )
            ).all()
            for r_id, r_conf in rep_rows:
                confidence_by_det_id[r_id] = float(r_conf)

        for item in run_result.detections:
            det_id = det_id_by_crop_key.get(item.crop_storage_key) or str(uuid.uuid4())
            frame_utc_str = (
                item.frame_utc.astimezone(timezone.utc)
                .isoformat()
                .replace("+00:00", "Z")
            )
            assigned_task, created = assign_cleanup_task(
                active_tasks,
                detection_id=det_id,
                waste_class=item.waste_class,
                confidence=item.confidence,
                frame_utc=frame_utc_str,
                latitude=item.latitude,
                longitude=item.longitude,
                gps_match_status=item.gps_match_status,
                is_synthetic_gps=item.is_synthetic_gps,
                detection_mode=run_result.detection_mode,
                is_mock=run_result.is_mock,
                dedup_radius_meters=dedup_radius_meters,
                confidence_by_detection_id=confidence_by_det_id,
            )
            if created and assigned_task is not None:
                if not assigned_task.id:
                    assigned_task.id = str(uuid.uuid4())
                db.add(assigned_task)
                db.flush()

            db.add(
                FrameDetection(
                    id=det_id,
                    job_id=job_id,
                    video_id=video_id,
                    cleanup_task_id=assigned_task.id if assigned_task is not None else None,
                    frame_index=item.frame_index,
                    frame_pts_sec=item.frame_pts_sec,
                    timestamp_source=item.timestamp_source,
                    frame_utc=frame_utc_str,
                    waste_class=item.waste_class,
                    confidence=item.confidence,
                    bbox_x1=item.bbox.x1,
                    bbox_y1=item.bbox.y1,
                    bbox_x2=item.bbox.x2,
                    bbox_y2=item.bbox.y2,
                    crop_storage_key=item.crop_storage_key,
                    latitude=item.latitude,
                    longitude=item.longitude,
                    gps_match_status=item.gps_match_status,
                    is_synthetic_gps=item.is_synthetic_gps,
                    detection_mode=run_result.detection_mode,
                    is_mock=run_result.is_mock,
                    model_name=run_result.model_name,
                    model_version=run_result.model_version,
                    policy_review_required=run_result.policy_review_required,
                )
            )

        validate_job_transition(job.status, "COMPLETED")
        now = _utc_now_iso()
        job.status = "COMPLETED"
        job.model_name = run_result.model_name
        job.model_version = run_result.model_version
        job.is_mock = run_result.is_mock
        job.frames_sampled = run_result.frames_sampled
        job.frames_unmatched_gps = run_result.frames_unmatched_gps
        job.detections_found = len(run_result.detections)
        job.error_code = None
        job.error_message = None
        job.completed_at = now
        job.updated_at = now
        db.commit()
    except Exception as exc:
        db.rollback()
        storage.cleanup_keys(created_crop_keys)
        code, msg = _map_exception_to_error(exc)
        _mark_job_failed(session_factory, job_id, code, msg)
    finally:
        db.close()
