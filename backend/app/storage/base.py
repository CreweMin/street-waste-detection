"""Abstract MediaStorage interface."""

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Iterable, Optional


class MediaStorage(ABC):
    """Storage interface enforcing UUID-keyed media persistence and safe access."""

    @abstractmethod
    def save_video(self, video_id: str, content: bytes) -> str:
        """Persist a video file and return its relative storage key (`videos/<id>.mp4`)."""

    @abstractmethod
    def save_gps_csv(self, video_id: str, content: bytes) -> str:
        """Persist a GPS CSV file and return its relative storage key (`gps/<id>.csv`)."""

    @abstractmethod
    def save_crop(self, job_id: str, detection_id: str, content: bytes) -> str:
        """Persist a detection crop JPEG and return its relative storage key."""

    @abstractmethod
    def resolve_path(
        self, storage_key: str, allowed_subdir: Optional[str] = None
    ) -> Path:
        """Resolve a storage key safely inside the storage root (and optional subdir)."""

    @abstractmethod
    def resolve_crop_path(self, storage_key: str) -> Path:
        """Resolve a crop storage key strictly inside the crops directory."""

    @abstractmethod
    def delete(self, storage_key: str) -> None:
        """Delete a file by storage key if it exists (no error if missing)."""

    @abstractmethod
    def cleanup_keys(self, storage_keys: Iterable[str]) -> None:
        """Best-effort cleanup of multiple storage keys on failure/rollback."""

    @abstractmethod
    def exists(self, storage_key: str) -> bool:
        """Return True if the resolved storage key exists as a regular file."""

    @abstractmethod
    def is_ready(self) -> bool:
        """Return True if the storage root exists and is writable."""
