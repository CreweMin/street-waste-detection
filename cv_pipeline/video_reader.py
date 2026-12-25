"""PTS-aware video frame sampling with explicit ``fps_fallback``.

Supports injected frame iterators for deterministic pure-Python unit testing
and lazily uses OpenCV (``cv2``) when reading real MP4 files.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, List, Optional, Union

from .models import VideoReadError


@dataclass(frozen=True)
class RawFrame:
    """Unfiltered frame record yielded from a video decoder or test fixture."""

    frame_index: int
    image: Any
    pts_sec: Optional[float] = None
    width_px: Optional[int] = None
    height_px: Optional[int] = None


@dataclass(frozen=True)
class SampledFrame:
    """A sampled frame annotated with elapsed timestamp and ``timestamp_source``."""

    frame_index: int
    frame_pts_sec: float
    timestamp_source: str
    image: Any
    width_px: Optional[int] = None
    height_px: Optional[int] = None


def _has_monotonic_pts(frames: List[RawFrame]) -> bool:
    if not frames:
        return False
    prev_pts: Optional[float] = None
    for frame in frames:
        pts = frame.pts_sec
        if pts is None or not math.isfinite(pts) or pts < 0.0:
            return False
        if prev_pts is not None and pts <= prev_pts:
            return False
        prev_pts = pts
    return True


def sample_frames_from_iterator(
    frames: Iterable[RawFrame],
    reported_fps: float,
    sample_interval_sec: float = 1.0,
) -> List[SampledFrame]:
    """Sample frames at ``sample_interval_sec`` using PTS when valid/monotonic.

    Falls back explicitly to ``frame_index / reported_fps`` with
    ``timestamp_source="fps_fallback"`` whenever PTS is unavailable or
    non-monotonic.
    """
    if sample_interval_sec <= 0.0 or not math.isfinite(sample_interval_sec):
        raise ValueError(
            f"sample_interval_sec must be finite and > 0.0, got {sample_interval_sec}."
        )

    all_frames = list(frames)
    if not all_frames:
        return []

    use_pts = _has_monotonic_pts(all_frames)
    if use_pts:
        timestamp_source = "pts"
    else:
        if reported_fps <= 0.0 or not math.isfinite(reported_fps):
            raise VideoReadError(
                f"PTS is unavailable/non-monotonic and reported_fps is invalid: {reported_fps}."
            )
        timestamp_source = "fps_fallback"

    sampled: List[SampledFrame] = []
    next_target_sec = 0.0
    epsilon = 1e-9

    for frame in all_frames:
        if use_pts:
            frame_sec = float(frame.pts_sec)  # type: ignore[arg-type]
        else:
            frame_sec = float(frame.frame_index) / float(reported_fps)

        if frame_sec + epsilon >= next_target_sec:
            sampled.append(
                SampledFrame(
                    frame_index=frame.frame_index,
                    frame_pts_sec=frame_sec,
                    timestamp_source=timestamp_source,
                    image=frame.image,
                    width_px=frame.width_px,
                    height_px=frame.height_px,
                )
            )
            # Advance past current timestamp to avoid double-sampling on long gaps
            steps = int(math.floor((frame_sec - next_target_sec + epsilon) / sample_interval_sec))
            next_target_sec += (steps + 1) * sample_interval_sec

    return sampled


def sample_video_frames(
    video_path: Optional[Union[str, Path]] = None,
    sample_interval_sec: float = 1.0,
    *,
    frames_override: Optional[Iterable[RawFrame]] = None,
    reported_fps_override: Optional[float] = None,
) -> List[SampledFrame]:
    """Read and sample frames from a video file or an injected frame iterator.

    When ``frames_override`` is supplied, OpenCV is not required.
    """
    if frames_override is not None:
        fps = reported_fps_override if reported_fps_override is not None else 0.0
        return sample_frames_from_iterator(
            frames_override,
            reported_fps=fps,
            sample_interval_sec=sample_interval_sec,
        )

    if video_path is None:
        raise VideoReadError("Either video_path or frames_override must be provided.")

    path = Path(video_path)
    if not path.is_file():
        raise VideoReadError(f"Video file not found: '{path}'.")

    try:
        import cv2  # type: ignore[import-not-found]
    except ImportError as exc:
        raise VideoReadError(
            "OpenCV (cv2) is not installed. Install opencv-python-headless to decode MP4 files, "
            "or pass frames_override for pure-Python execution."
        ) from exc

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise VideoReadError(f"Failed to open video file: '{path}'.")

    try:
        reported_fps = (
            float(reported_fps_override)
            if reported_fps_override is not None
            else float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        )
        width_px = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0) or None
        height_px = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0) or None

        raw_frames: List[RawFrame] = []
        frame_index = 0
        while True:
            ok, image = cap.read()
            if not ok:
                break
            pos_msec = cap.get(cv2.CAP_PROP_POS_MSEC)
            pts_sec: Optional[float] = None
            if pos_msec is not None and math.isfinite(pos_msec) and pos_msec >= 0.0:
                pts_sec = float(pos_msec) / 1000.0
            raw_frames.append(
                RawFrame(
                    frame_index=frame_index,
                    image=image,
                    pts_sec=pts_sec,
                    width_px=width_px,
                    height_px=height_px,
                )
            )
            frame_index += 1
    finally:
        cap.release()

    return sample_frames_from_iterator(
        raw_frames,
        reported_fps=reported_fps,
        sample_interval_sec=sample_interval_sec,
    )
