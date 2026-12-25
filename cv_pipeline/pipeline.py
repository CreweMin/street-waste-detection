"""Orchestrator combining frame sampling, UTC GPS sync, and ``BaseDetector``."""

from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable, List, Optional, Union

from .detector_base import BaseDetector
from .gps_sync import compute_frame_utc, match_frame_to_gps, validate_timeline_overlap
from .mock_detector import MockDetector
from .models import (
    BoundingBox,
    DetectionItem,
    DetectionRunResult,
    FrameContext,
    GpsTrack,
)
from .video_reader import RawFrame, sample_video_frames
from .yolo_detector import YoloDetector

# Hook signature for M5 crop generator:
# (job_id, detection_id, frame_image, bbox, waste_class) -> crop_storage_key
CropWriter = Callable[[str, str, Any, BoundingBox, str], str]


def create_detector(detection_mode: str = "mock", **kwargs: Any) -> BaseDetector:
    """Instantiate a ``BaseDetector`` for the requested mode (``mock`` or ``real``)."""
    if detection_mode == "mock":
        return MockDetector(**kwargs)
    if detection_mode == "real":
        return YoloDetector(**kwargs)
    raise ValueError(f"Unsupported detection_mode '{detection_mode}'. Expected 'mock' or 'real'.")


def default_crop_key_builder(
    job_id: str,
    detection_id: str,
    frame_image: Any,
    bbox: BoundingBox,
    waste_class: str,
) -> str:
    """Return the contract-compliant relative crop key without writing to disk."""
    del frame_image, bbox, waste_class
    return f"crops/{job_id}/{detection_id}.jpg"


def run_pipeline(
    *,
    job_id: str,
    detector: BaseDetector,
    gps_track: GpsTrack,
    video_start_utc: datetime,
    video_path: Optional[Union[str, Path]] = None,
    gps_time_offset_sec: float = 0.0,
    sample_interval_sec: float = 1.0,
    confidence_threshold: float = 0.35,
    max_gps_gap_sec: float = 10.0,
    check_timeline_overlap: bool = True,
    frames_override: Optional[Iterable[RawFrame]] = None,
    reported_fps_override: Optional[float] = None,
    video_duration_sec: Optional[float] = None,
    crop_writer: Optional[CropWriter] = None,
    id_factory: Optional[Callable[[], str]] = None,
) -> DetectionRunResult:
    """Run frame sampling, UTC GPS sync, and detection, returning a ``DetectionRunResult``.

    This function performs zero database writes and preserves full provenance
    (``detection_mode``, ``is_mock``, ``model_name``, ``model_version``,
    ``policy_review_required``, and ``is_synthetic_gps``).
    """
    sampled_frames = sample_video_frames(
        video_path=video_path,
        sample_interval_sec=sample_interval_sec,
        frames_override=frames_override,
        reported_fps_override=reported_fps_override,
    )

    if check_timeline_overlap:
        if video_duration_sec is not None:
            duration_sec = video_duration_sec
        elif sampled_frames:
            duration_sec = sampled_frames[-1].frame_pts_sec
        else:
            duration_sec = 0.0
        validate_timeline_overlap(
            track=gps_track,
            video_start_utc=video_start_utc,
            video_duration_sec=duration_sec,
            gps_time_offset_sec=gps_time_offset_sec,
        )

    writer = default_crop_key_builder if crop_writer is None else crop_writer
    make_id = (lambda: uuid.uuid4().hex) if id_factory is None else id_factory

    detections: List[DetectionItem] = []
    frames_unmatched_gps = 0

    for frame in sampled_frames:
        frame_utc = compute_frame_utc(
            video_start_utc=video_start_utc,
            frame_pts_sec=frame.frame_pts_sec,
            gps_time_offset_sec=gps_time_offset_sec,
        )
        gps_match = match_frame_to_gps(
            frame_utc=frame_utc,
            track=gps_track,
            max_gps_gap_sec=max_gps_gap_sec,
        )
        if gps_match.gps_match_status == "unmatched":
            frames_unmatched_gps += 1

        context = FrameContext(
            frame_index=frame.frame_index,
            frame_pts_sec=frame.frame_pts_sec,
            timestamp_source=frame.timestamp_source,
            frame_utc=frame_utc,
            width_px=frame.width_px,
            height_px=frame.height_px,
        )
        raw_detections = detector.detect(frame.image, context)
        for raw in raw_detections:
            if raw.confidence < confidence_threshold:
                continue
            det_id = make_id()
            crop_key = writer(job_id, det_id, frame.image, raw.bbox, raw.waste_class)
            detections.append(
                DetectionItem(
                    frame_index=frame.frame_index,
                    frame_pts_sec=frame.frame_pts_sec,
                    timestamp_source=frame.timestamp_source,
                    frame_utc=frame_utc,
                    waste_class=raw.waste_class,
                    confidence=raw.confidence,
                    bbox=raw.bbox,
                    crop_storage_key=crop_key,
                    latitude=gps_match.latitude,
                    longitude=gps_match.longitude,
                    gps_match_status=gps_match.gps_match_status,
                    is_synthetic_gps=gps_match.is_synthetic_gps,
                )
            )

    return DetectionRunResult(
        job_id=job_id,
        detection_mode=detector.mode,
        is_mock=(detector.mode == "mock"),
        model_name=detector.model_name,
        model_version=detector.model_version,
        policy_review_required=True,
        frames_sampled=len(sampled_frames),
        frames_unmatched_gps=frames_unmatched_gps,
        detections=detections,
    )
