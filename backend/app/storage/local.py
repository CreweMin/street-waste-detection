"""Local filesystem MediaStorage with UUIDv4 keys and strict traversal protection."""

from pathlib import Path, PurePosixPath
from typing import Iterable, Optional
import uuid

from app.errors import INVALID_PATH, AppError
from app.storage.base import MediaStorage


VIDEOS_SUBDIR = "videos"
GPS_SUBDIR = "gps"
CROPS_SUBDIR = "crops"


def validate_uuid4(value: str, field_name: str = "id") -> str:
    """Validate that `value` is a canonical UUIDv4 string."""
    if not isinstance(value, str) or "\x00" in value:
        raise AppError(
            status_code=400,
            code=INVALID_PATH,
            message=f"Invalid {field_name}: must be a valid UUIDv4.",
            details={"field": field_name},
        )
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError, TypeError) as exc:
        raise AppError(
            status_code=400,
            code=INVALID_PATH,
            message=f"Invalid {field_name}: must be a valid UUIDv4.",
            details={"field": field_name},
        ) from exc
    if parsed.version != 4 or str(parsed) != value.lower():
        raise AppError(
            status_code=400,
            code=INVALID_PATH,
            message=f"Invalid {field_name}: must be a valid UUIDv4.",
            details={"field": field_name},
        )
    return str(parsed)


class LocalMediaStorage(MediaStorage):
    """Stores media strictly inside `root` using UUIDv4 filenames."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()

    def ensure_directories(self) -> None:
        """Create root and expected media subdirectories if missing."""
        for subdir in (VIDEOS_SUBDIR, GPS_SUBDIR, CROPS_SUBDIR):
            (self.root / subdir).mkdir(parents=True, exist_ok=True)

    def _validate_key_syntax(self, storage_key: str) -> PurePosixPath:
        if not isinstance(storage_key, str) or not storage_key.strip():
            raise AppError(
                status_code=400,
                code=INVALID_PATH,
                message="Storage key must be a non-empty relative path.",
            )
        if "\x00" in storage_key:
            raise AppError(
                status_code=400,
                code=INVALID_PATH,
                message="Storage key contains null byte.",
            )
        if "\\" in storage_key:
            raise AppError(
                status_code=400,
                code=INVALID_PATH,
                message="Storage key must use forward slashes only.",
            )
        if storage_key.startswith("/"):
            raise AppError(
                status_code=400,
                code=INVALID_PATH,
                message="Absolute paths are not allowed.",
            )
        if len(storage_key) >= 2 and storage_key[1] == ":" and storage_key[0].isalpha():
            raise AppError(
                status_code=400,
                code=INVALID_PATH,
                message="Absolute drive paths are not allowed.",
            )
        pure = PurePosixPath(storage_key)
        if pure.is_absolute():
            raise AppError(
                status_code=400,
                code=INVALID_PATH,
                message="Absolute paths are not allowed.",
            )
        for part in pure.parts:
            if part in ("..", ""):
                raise AppError(
                    status_code=400,
                    code=INVALID_PATH,
                    message="Path traversal segments are not allowed.",
                )
        return pure

    def resolve_path(
        self, storage_key: str, allowed_subdir: Optional[str] = None
    ) -> Path:
        pure = self._validate_key_syntax(storage_key)
        base_dir = self.root.resolve()
        if allowed_subdir is not None:
            subdir_pure = self._validate_key_syntax(allowed_subdir)
            if not pure.parts or pure.parts[0] != subdir_pure.parts[0]:
                raise AppError(
                    status_code=400,
                    code=INVALID_PATH,
                    message=f"Storage key must reside under '{allowed_subdir}/'.",
                )
            base_dir = (self.root / allowed_subdir).resolve()

        candidate = (self.root / Path(*pure.parts)).resolve()
        if not candidate.is_relative_to(base_dir):
            raise AppError(
                status_code=400,
                code=INVALID_PATH,
                message="Resolved path escapes the allowed media root.",
            )
        if candidate == base_dir:
            raise AppError(
                status_code=400,
                code=INVALID_PATH,
                message="Storage key cannot refer to the media directory itself.",
            )
        return candidate

    def resolve_crop_path(self, storage_key: str) -> Path:
        return self.resolve_path(storage_key, allowed_subdir=CROPS_SUBDIR)

    def resolve_video_path(self, storage_key: str) -> Path:
        return self.resolve_path(storage_key, allowed_subdir=VIDEOS_SUBDIR)

    def _write_bytes(self, storage_key: str, content: bytes, subdir: str) -> str:
        target = self.resolve_path(storage_key, allowed_subdir=subdir)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return storage_key

    def save_video(self, video_id: str, content: bytes) -> str:
        safe_id = validate_uuid4(video_id, "video_id")
        key = f"{VIDEOS_SUBDIR}/{safe_id}.mp4"
        return self._write_bytes(key, content, VIDEOS_SUBDIR)

    def save_gps_csv(self, video_id: str, content: bytes) -> str:
        safe_id = validate_uuid4(video_id, "video_id")
        key = f"{GPS_SUBDIR}/{safe_id}.csv"
        return self._write_bytes(key, content, GPS_SUBDIR)

    def save_crop(self, job_id: str, detection_id: str, content: bytes) -> str:
        safe_job_id = validate_uuid4(job_id, "job_id")
        safe_det_id = validate_uuid4(detection_id, "detection_id")
        key = f"{CROPS_SUBDIR}/{safe_job_id}/{safe_det_id}.jpg"
        return self._write_bytes(key, content, CROPS_SUBDIR)

    def delete(self, storage_key: str) -> None:
        target = self.resolve_path(storage_key)
        try:
            if target.is_file() or target.is_symlink():
                target.unlink()
        except OSError:
            pass

    def cleanup_keys(self, storage_keys: Iterable[str]) -> None:
        for key in storage_keys:
            try:
                self.delete(key)
            except AppError:
                continue

    def exists(self, storage_key: str) -> bool:
        try:
            target = self.resolve_path(storage_key)
        except AppError:
            return False
        return target.is_file()

    def is_ready(self) -> bool:
        try:
            self.ensure_directories()
            return self.root.is_dir()
        except OSError:
            return False
