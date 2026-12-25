"""Integration tests for FastAPI endpoints (requires fastapi, sqlalchemy, httpx, pytest)."""

from pathlib import Path
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.config import Settings
from app.db.models import FrameDetection, GpsPoint, UploadJob, Video
from app.main import create_app


VALID_CSV = (
    "timestamp_utc,latitude,longitude\n"
    "2026-12-25T08:00:00Z,35.681236,139.767125\n"
    "2026-12-25T08:00:01Z,35.681250,139.767140\n"
).encode("utf-8")


@pytest.fixture()
def client(tmp_path: Path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        data_media_root=tmp_path / "media",
        max_video_upload_bytes=1024,
        max_gps_csv_upload_bytes=512,
    )
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client, app, tmp_path


def _assert_error_envelope(payload: dict, expected_code: str) -> None:
    assert "error" in payload
    err = payload["error"]
    assert set(err.keys()) == {"code", "message", "details", "request_id"}
    assert err["code"] == expected_code
    assert isinstance(err["message"], str) and err["message"]
    assert isinstance(err["details"], dict)
    assert isinstance(err["request_id"], str) and err["request_id"]


def _count_rows(app, model) -> int:
    with app.state.session_factory() as db:
        return int(db.execute(select(func.count()).select_from(model)).scalar_one())


def test_health_endpoint(client) -> None:
    test_client, _app, _tmp = client
    resp = test_client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {
        "status": "ok",
        "database": "sqlite",
        "storage_ready": True,
    }


def test_t1_valid_upload_and_list_videos(client) -> None:
    test_client, app, tmp_path = client
    resp = test_client.post(
        "/api/videos",
        files={
            "video": ("../../evil_name.mp4", b"fake-mp4-data", "video/mp4"),
            "gps_csv": ("track.csv", VALID_CSV, "text/csv"),
        },
        data={
            "video_start_utc": "2026-12-25T08:00:00Z",
            "detection_mode": "mock",
            "gps_time_offset_sec": "0.5",
        },
    )
    assert resp.status_code == 202
    body = resp.json()
    assert body["status"] == "QUEUED"
    assert body["detection_mode"] == "mock"
    assert body["is_mock"] is True
    assert body["gps_source"] == "synthetic_csv"
    assert body["is_synthetic_gps"] is True
    assert body["gps_time_offset_sec"] == 0.5
    assert body["video_start_utc"] == "2026-12-25T08:00:00Z"

    # UUIDv4 files saved on disk (never client filename).
    media_root = tmp_path / "media"
    assert (media_root / "videos" / f"{body['video_id']}.mp4").is_file()
    assert (media_root / "gps" / f"{body['video_id']}.csv").is_file()
    assert not (media_root / "videos" / "evil_name.mp4").exists()

    assert _count_rows(app, Video) == 1
    assert _count_rows(app, GpsPoint) == 2
    assert _count_rows(app, UploadJob) == 1

    list_resp = test_client.get("/api/videos")
    assert list_resp.status_code == 200
    items = list_resp.json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == body["video_id"]
    assert items[0]["original_filename"] == "evil_name.mp4"
    assert items[0]["gps_point_count"] == 2
    assert items[0]["is_synthetic_gps"] is True


def test_t1_rejects_invalid_extension_no_orphans(client) -> None:
    test_client, app, tmp_path = client
    resp = test_client.post(
        "/api/videos",
        files={
            "video": ("bad.avi", b"fake-avi", "video/x-msvideo"),
            "gps_csv": ("track.csv", VALID_CSV, "text/csv"),
        },
        data={"video_start_utc": "2026-12-25T08:00:00Z"},
    )
    assert resp.status_code == 400
    _assert_error_envelope(resp.json(), "INVALID_FILE_TYPE")
    assert _count_rows(app, Video) == 0
    assert _count_rows(app, GpsPoint) == 0
    assert _count_rows(app, UploadJob) == 0
    assert list((tmp_path / "media" / "videos").glob("*")) == []


def test_t1_rejects_oversized_video_no_orphans(client) -> None:
    test_client, app, tmp_path = client
    resp = test_client.post(
        "/api/videos",
        files={
            "video": ("huge.mp4", b"x" * 2048, "video/mp4"),
            "gps_csv": ("track.csv", VALID_CSV, "text/csv"),
        },
        data={"video_start_utc": "2026-12-25T08:00:00Z"},
    )
    assert resp.status_code == 413
    _assert_error_envelope(resp.json(), "FILE_TOO_LARGE")
    assert _count_rows(app, Video) == 0
    assert _count_rows(app, UploadJob) == 0
    assert list((tmp_path / "media" / "videos").glob("*")) == []


def test_t1_missing_video_start_utc_returns_422(client) -> None:
    test_client, app, _tmp = client
    resp = test_client.post(
        "/api/videos",
        files={
            "video": ("ok.mp4", b"mp4", "video/mp4"),
            "gps_csv": ("track.csv", VALID_CSV, "text/csv"),
        },
    )
    assert resp.status_code == 422
    _assert_error_envelope(resp.json(), "MISSING_VIDEO_START_TIME")
    assert _count_rows(app, Video) == 0


def test_t2_invalid_gps_csv_no_orphans(client) -> None:
    test_client, app, tmp_path = client
    bad_csv = b"timestamp_utc,latitude,longitude\n2026-12-25T08:00:00Z,99.0,139.7\n"
    resp = test_client.post(
        "/api/videos",
        files={
            "video": ("ok.mp4", b"mp4-data", "video/mp4"),
            "gps_csv": ("track.csv", bad_csv, "text/csv"),
        },
        data={"video_start_utc": "2026-12-25T08:00:00Z"},
    )
    assert resp.status_code == 400
    _assert_error_envelope(resp.json(), "INVALID_GPS_CSV")
    assert _count_rows(app, Video) == 0
    assert _count_rows(app, GpsPoint) == 0
    assert _count_rows(app, UploadJob) == 0
    assert list((tmp_path / "media" / "videos").glob("*")) == []
    assert list((tmp_path / "media" / "gps").glob("*")) == []


def test_t10_crop_endpoint_security_and_serving(client) -> None:
    test_client, app, _tmp = client

    # Non-UUID ID rejected with 400 INVALID_PATH
    bad_resp = test_client.get("/api/media/crops/not-a-valid-uuid")
    assert bad_resp.status_code == 400
    _assert_error_envelope(bad_resp.json(), "INVALID_PATH")

    # Missing detection ID returns 404 RESOURCE_NOT_FOUND
    missing_id = str(uuid.uuid4())
    not_found = test_client.get(f"/api/media/crops/{missing_id}")
    assert not_found.status_code == 404
    _assert_error_envelope(not_found.json(), "RESOURCE_NOT_FOUND")

    # Seed valid detection + malicious crop key detection
    video_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    det_ok_id = str(uuid.uuid4())
    det_bad_id = str(uuid.uuid4())
    crop_key = app.state.storage.save_crop(job_id, det_ok_id, b"\xff\xd8\xff\xe0jpeg")

    with app.state.session_factory() as db:
        db.add(
            Video(
                id=video_id,
                original_filename="sample.mp4",
                storage_key=f"videos/{video_id}.mp4",
                gps_storage_key=f"gps/{video_id}.csv",
                content_type="video/mp4",
                file_size_bytes=10,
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
                status="COMPLETED",
                detection_mode="mock",
                is_mock=True,
            )
        )
        db.add(
            FrameDetection(
                id=det_ok_id,
                job_id=job_id,
                video_id=video_id,
                frame_index=0,
                frame_pts_sec=0.0,
                timestamp_source="pts",
                frame_utc="2026-12-25T08:00:00Z",
                waste_class="plastic_bottle",
                confidence=0.9,
                bbox_x1=1.0,
                bbox_y1=1.0,
                bbox_x2=10.0,
                bbox_y2=10.0,
                crop_storage_key=crop_key,
                latitude=35.68,
                longitude=139.76,
                gps_match_status="exact",
                is_synthetic_gps=True,
                detection_mode="mock",
                is_mock=True,
                model_name="mock-detector",
                model_version="1.0.0",
            )
        )
        db.add(
            FrameDetection(
                id=det_bad_id,
                job_id=job_id,
                video_id=video_id,
                frame_index=1,
                frame_pts_sec=1.0,
                timestamp_source="pts",
                frame_utc="2026-12-25T08:00:01Z",
                waste_class="plastic_bottle",
                confidence=0.9,
                bbox_x1=1.0,
                bbox_y1=1.0,
                bbox_x2=10.0,
                bbox_y2=10.0,
                crop_storage_key="crops/../../etc/passwd",
                latitude=35.68,
                longitude=139.76,
                gps_match_status="exact",
                is_synthetic_gps=True,
                detection_mode="mock",
                is_mock=True,
                model_name="mock-detector",
                model_version="1.0.0",
            )
        )
        db.commit()

    ok_resp = test_client.get(f"/api/media/crops/{det_ok_id}")
    assert ok_resp.status_code == 200
    assert ok_resp.headers["content-type"].startswith("image/jpeg")

    traversal_resp = test_client.get(f"/api/media/crops/{det_bad_id}")
    assert traversal_resp.status_code == 400
    _assert_error_envelope(traversal_resp.json(), "INVALID_PATH")
