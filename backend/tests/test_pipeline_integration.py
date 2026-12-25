"""End-to-end M6 integration test: upload -> BackgroundTasks -> cv_pipeline -> tasks/crops."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures" / "synthetic_sample"
SAMPLE_VIDEO = FIXTURE_DIR / "sample_road.mp4"
SAMPLE_GPS = FIXTURE_DIR / "sample_gps.csv"


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'm6_e2e.db'}",
        data_media_root=tmp_path / "media",
    )


def test_m6_vertical_slice_mock_mode_end_to_end(tmp_path: Path) -> None:
    """POST /api/videos -> COMPLETED job -> OPEN tasks -> detections -> crop JPEG."""
    assert SAMPLE_VIDEO.is_file(), f"Missing fixture: {SAMPLE_VIDEO}"
    assert SAMPLE_GPS.is_file(), f"Missing fixture: {SAMPLE_GPS}"

    app = create_app(_make_settings(tmp_path))
    with TestClient(app) as client:
        upload_resp = client.post(
            "/api/videos",
            files={
                "video": ("sample_road.mp4", SAMPLE_VIDEO.read_bytes(), "video/mp4"),
                "gps_csv": ("sample_gps.csv", SAMPLE_GPS.read_bytes(), "text/csv"),
            },
            data={
                "video_start_utc": "2026-12-25T08:00:00Z",
                "detection_mode": "mock",
                "gps_time_offset_sec": "0.0",
                "sample_interval_sec": "1.0",
                "confidence_threshold": "0.35",
            },
        )
        assert upload_resp.status_code == 202
        job_id = upload_resp.json()["job_id"]

        # TestClient executes FastAPI BackgroundTasks synchronously before returning.
        job_resp = client.get(f"/api/jobs/{job_id}")
        assert job_resp.status_code == 200
        job = job_resp.json()
        assert job["status"] == "COMPLETED"
        assert job["detection_mode"] == "mock"
        assert job["is_mock"] is True
        assert job["model_name"] == "mock-detector"
        assert job["attempt_count"] == 1
        assert job["frames_sampled"] > 0
        assert job["detections_found"] > 0
        assert job["error_code"] is None

        det_resp = client.get(f"/api/detections?job_id={job_id}")
        assert det_resp.status_code == 200
        detections = det_resp.json()["items"]
        assert len(detections) == job["detections_found"]
        for det in detections:
            assert det["is_synthetic_gps"] is True
            assert det["detection_mode"] == "mock"
            assert det["is_mock"] is True
            assert det["policy_review_required"] is True

        # Verify controlled crop image serving works for the first detection
        crop_resp = client.get(detections[0]["evidence_image_url"])
        assert crop_resp.status_code == 200
        assert crop_resp.headers["content-type"].startswith("image/jpeg")
        assert len(crop_resp.content) > 0

        # Verify at least one OPEN cleanup task was created with honest provenance
        tasks_resp = client.get("/api/tasks?status=OPEN&detection_mode=mock")
        assert tasks_resp.status_code == 200
        tasks = tasks_resp.json()["items"]
        assert len(tasks) >= 1
        for task in tasks:
            assert task["status"] == "OPEN"
            assert task["is_synthetic_gps"] is True
            assert task["is_mock"] is True
            assert task["detection_count"] >= 1


def test_m6_real_mode_fails_honestly_without_mock_fallback(tmp_path: Path) -> None:
    """Requesting detection_mode='real' must NOT silently fall back to mock mode."""
    app = create_app(_make_settings(tmp_path))
    with TestClient(app) as client:
        upload_resp = client.post(
            "/api/videos",
            files={
                "video": ("sample_road.mp4", SAMPLE_VIDEO.read_bytes(), "video/mp4"),
                "gps_csv": ("sample_gps.csv", SAMPLE_GPS.read_bytes(), "text/csv"),
            },
            data={
                "video_start_utc": "2026-12-25T08:00:00Z",
                "detection_mode": "real",
            },
        )
        assert upload_resp.status_code == 202
        job_id = upload_resp.json()["job_id"]

        job = client.get(f"/api/jobs/{job_id}").json()
        assert job["status"] == "FAILED"
        assert job["is_mock"] is False
        assert job["error_code"] == "INTERNAL_ERROR"
        assert "mock" in job["error_message"].lower()
