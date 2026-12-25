"""Integration tests for M3: jobs, recovery, safe retry, detections, and tasks (T7, T8, T12)."""

from pathlib import Path
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.db.init_db import init_db
from app.db.models import CleanupTask, FrameDetection, UploadJob, Video
from app.db.session import create_db_engine, create_session_factory
from app.main import create_app
from app.storage.local import LocalMediaStorage


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'm3.db'}",
        data_media_root=tmp_path / "media",
    )


def _seed_video_and_job(
    session_factory,
    *,
    status: str = "QUEUED",
    attempt_count: int = 0,
    error_code: str = None,
) -> tuple:
    video_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    with session_factory() as db:
        db.add(
            Video(
                id=video_id,
                original_filename="road.mp4",
                storage_key=f"videos/{video_id}.mp4",
                gps_storage_key=f"gps/{video_id}.csv",
                content_type="video/mp4",
                file_size_bytes=128,
                video_start_utc="2026-12-25T08:00:00Z",
                video_start_source="user_supplied",
                gps_source="synthetic_csv",
                is_synthetic_gps=True,
            )
        )
        db.add(
            UploadJob(
                id=job_id,
                video_id=video_id,
                status=status,
                detection_mode="mock",
                is_mock=True,
                attempt_count=attempt_count,
                error_code=error_code,
            )
        )
        db.commit()
    return video_id, job_id


def _seed_detection(session_factory, storage: LocalMediaStorage, job_id: str, video_id: str, task_id=None) -> tuple:
    det_id = str(uuid.uuid4())
    crop_key = storage.save_crop(job_id, det_id, b"\xff\xd8\xff\xe0crop")
    with session_factory() as db:
        db.add(
            FrameDetection(
                id=det_id,
                job_id=job_id,
                video_id=video_id,
                cleanup_task_id=task_id,
                frame_index=0,
                frame_pts_sec=0.0,
                timestamp_source="pts",
                frame_utc="2026-12-25T08:00:00Z",
                waste_class="plastic_bottle",
                confidence=0.9,
                bbox_x1=10.0,
                bbox_y1=20.0,
                bbox_x2=50.0,
                bbox_y2=80.0,
                crop_storage_key=crop_key,
                latitude=35.6812,
                longitude=139.7671,
                gps_match_status="exact",
                is_synthetic_gps=True,
                detection_mode="mock",
                is_mock=True,
                model_name="mock-detector",
                model_version="1.0.0",
            )
        )
        db.commit()
    return det_id, crop_key


def test_t12_startup_recovery_marks_in_flight_jobs_failed(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    engine = create_db_engine(settings.database_url)
    init_db(engine)
    sf = create_session_factory(engine)
    storage = LocalMediaStorage(settings.data_media_root)
    storage.ensure_directories()

    _v1, proc_job_id = _seed_video_and_job(sf, status="PROCESSING", attempt_count=1)
    _v2, queued_job_id = _seed_video_and_job(sf, status="QUEUED", attempt_count=0)
    _v3, done_job_id = _seed_video_and_job(sf, status="COMPLETED", attempt_count=1)
    engine.dispose()

    app = create_app(settings)
    with TestClient(app) as client:
        assert app.state.recovered_jobs_on_startup == 2

        proc_resp = client.get(f"/api/jobs/{proc_job_id}")
        assert proc_resp.status_code == 200
        proc = proc_resp.json()
        assert proc["status"] == "FAILED"
        assert proc["error_code"] == "PROCESS_RESTARTED"
        assert "Retry to reprocess" in proc["error_message"]
        assert proc["completed_at"] is not None

        queued_resp = client.get(f"/api/jobs/{queued_job_id}")
        assert queued_resp.status_code == 200
        assert queued_resp.json()["status"] == "FAILED"
        assert queued_resp.json()["error_code"] == "PROCESS_RESTARTED"

        done_resp = client.get(f"/api/jobs/{done_job_id}")
        assert done_resp.status_code == 200
        assert done_resp.json()["status"] == "COMPLETED"
        assert done_resp.json()["error_code"] is None


def test_t12_retry_cleans_stale_detections_and_rejects_non_failed(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    app = create_app(settings)
    with TestClient(app) as client:
        sf = app.state.session_factory
        storage = app.state.storage

        v_fail, failed_job_id = _seed_video_and_job(
            sf, status="FAILED", attempt_count=2, error_code="PROCESS_RESTARTED"
        )
        _det_id, crop_key = _seed_detection(sf, storage, failed_job_id, v_fail)
        assert storage.exists(crop_key)

        retry_resp = client.post(f"/api/jobs/{failed_job_id}/retry")
        assert retry_resp.status_code == 202
        body = retry_resp.json()
        assert body["id"] == failed_job_id
        assert body["status"] == "QUEUED"
        assert body["attempt_count"] == 2  # preserved

        # Stale detection row and crop file are removed
        assert not storage.exists(crop_key)
        det_list = client.get(f"/api/detections?job_id={failed_job_id}")
        assert det_list.status_code == 200
        assert det_list.json()["items"] == []

        # Retrying a QUEUED job returns 409 INVALID_JOB_STATE
        conflict_resp = client.post(f"/api/jobs/{failed_job_id}/retry")
        assert conflict_resp.status_code == 409
        assert conflict_resp.json()["error"]["code"] == "INVALID_JOB_STATE"

        # Retrying a COMPLETED job returns 409 INVALID_JOB_STATE
        _v_done, done_job_id = _seed_video_and_job(sf, status="COMPLETED", attempt_count=1)
        done_conflict = client.post(f"/api/jobs/{done_job_id}/retry")
        assert done_conflict.status_code == 409
        assert done_conflict.json()["error"]["code"] == "INVALID_JOB_STATE"


def test_t7_and_t8_task_lifecycle_filters_and_persistence(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    task_id = str(uuid.uuid4())
    other_task_id = str(uuid.uuid4())

    app1 = create_app(settings)
    with TestClient(app1) as client:
        sf = app1.state.session_factory
        storage = app1.state.storage
        video_id, job_id = _seed_video_and_job(sf, status="COMPLETED", attempt_count=1)
        det_id, _crop_key = _seed_detection(sf, storage, job_id, video_id, task_id=task_id)

        with sf() as db:
            db.add(
                CleanupTask(
                    id=task_id,
                    primary_class="plastic_bottle",
                    status="OPEN",
                    latitude=35.6812,
                    longitude=139.7671,
                    is_synthetic_gps=True,
                    is_mock=True,
                    detection_mode="mock",
                    detection_count=1,
                    representative_detection_id=det_id,
                    first_seen_utc="2026-12-25T08:00:00Z",
                    last_seen_utc="2026-12-25T08:00:00Z",
                )
            )
            db.add(
                CleanupTask(
                    id=other_task_id,
                    primary_class="cardboard",
                    status="OPEN",
                    latitude=34.0000,
                    longitude=135.0000,
                    is_synthetic_gps=True,
                    is_mock=False,
                    detection_mode="real",
                    detection_count=1,
                    first_seen_utc="2026-12-25T08:00:00Z",
                    last_seen_utc="2026-12-25T08:00:00Z",
                )
            )
            db.commit()

        # bbox filter returns only the Tokyo task
        bbox_resp = client.get("/api/tasks?bbox=139.70,35.60,139.80,35.70")
        assert bbox_resp.status_code == 200
        assert [t["id"] for t in bbox_resp.json()["items"]] == [task_id]

        # Task detail includes linked detection
        detail_resp = client.get(f"/api/tasks/{task_id}")
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert len(detail["detections"]) == 1
        assert detail["detections"][0]["id"] == det_id

        # Valid transitions: OPEN -> IN_PROGRESS -> RESOLVED
        r1 = client.patch(
            f"/api/tasks/{task_id}",
            json={"status": "IN_PROGRESS", "notes": "Crew dispatched"},
        )
        assert r1.status_code == 200
        assert r1.json()["status"] == "IN_PROGRESS"

        r2 = client.patch(f"/api/tasks/{task_id}", json={"status": "RESOLVED"})
        assert r2.status_code == 200
        assert r2.json()["status"] == "RESOLVED"

        # Invalid transition: RESOLVED -> DISMISSED returns 409 INVALID_TASK_TRANSITION
        r_bad = client.patch(f"/api/tasks/{task_id}", json={"status": "DISMISSED"})
        assert r_bad.status_code == 409
        assert r_bad.json()["error"]["code"] == "INVALID_TASK_TRANSITION"

    # Re-open app against same SQLite DB (T7 persistence)
    app2 = create_app(settings)
    with TestClient(app2) as client2:
        persisted = client2.get(f"/api/tasks/{task_id}")
        assert persisted.status_code == 200
        assert persisted.json()["status"] == "RESOLVED"
        assert persisted.json()["notes"] == "Crew dispatched"
