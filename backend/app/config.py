"""Environment-driven application configuration."""

from dataclasses import dataclass, field
import os
from pathlib import Path
from typing import List


def _get_int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def _get_float_env(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return float(raw)


def _get_origins_env(name: str, default: str) -> List[str]:
    raw = os.getenv(name, default)
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment variables matching .env.example."""

    database_url: str = field(
        default_factory=lambda: os.getenv("DATABASE_URL", "sqlite:///./data/app.db")
    )
    data_media_root: Path = field(
        default_factory=lambda: Path(os.getenv("DATA_MEDIA_ROOT", "./data/media"))
    )
    max_video_upload_bytes: int = field(
        default_factory=lambda: _get_int_env("MAX_VIDEO_UPLOAD_BYTES", 209715200)
    )
    max_gps_csv_upload_bytes: int = field(
        default_factory=lambda: _get_int_env("MAX_GPS_CSV_UPLOAD_BYTES", 10485760)
    )
    default_gps_time_offset_sec: float = field(
        default_factory=lambda: _get_float_env("DEFAULT_GPS_TIME_OFFSET_SEC", 0.0)
    )
    default_sample_interval_sec: float = field(
        default_factory=lambda: _get_float_env("DEFAULT_SAMPLE_INTERVAL_SEC", 1.0)
    )
    max_gps_gap_sec: float = field(
        default_factory=lambda: _get_float_env("MAX_GPS_GAP_SEC", 10.0)
    )
    default_detection_mode: str = field(
        default_factory=lambda: os.getenv("DEFAULT_DETECTION_MODE", "mock")
    )
    default_confidence_threshold: float = field(
        default_factory=lambda: _get_float_env("DEFAULT_CONFIDENCE_THRESHOLD", 0.35)
    )
    default_dedup_radius_meters: float = field(
        default_factory=lambda: _get_float_env("DEFAULT_DEDUP_RADIUS_METERS", 10.0)
    )
    cors_allowed_origins: List[str] = field(
        default_factory=lambda: _get_origins_env(
            "CORS_ALLOWED_ORIGINS", "http://localhost:5173"
        )
    )


def get_settings() -> Settings:
    """Create a Settings snapshot from current environment variables."""
    return Settings()
