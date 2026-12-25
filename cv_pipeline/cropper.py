"""Annotated evidence JPEG cropper with path traversal protection."""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any, Callable, Optional, Tuple, Union

from .models import WASTE_CLASSES, BoundingBox, CvPipelineError

_SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_BBOX_COLOR_BGR = (0, 180, 255)  # High-contrast amber-orange for evidence boxes
_LABEL_BG_BGR = (20, 20, 20)
_LABEL_FG_BGR = (255, 255, 255)


def _validate_segment(value: str, label: str) -> str:
    if not isinstance(value, str) or not value or value in (".", ".."):
        raise CvPipelineError(
            f"Invalid {label} for crop storage path: '{value}'.",
            error_code="INVALID_PATH",
        )
    if "\x00" in value or "/" in value or "\\" in value or ".." in value:
        raise CvPipelineError(
            f"Path traversal characters forbidden in {label}: '{value}'.",
            error_code="INVALID_PATH",
        )
    if not _SAFE_SEGMENT_RE.match(value):
        raise CvPipelineError(
            f"Unsupported characters in {label}: '{value}'.",
            error_code="INVALID_PATH",
        )
    return value


def resolve_crop_path(
    media_root: Union[str, Path],
    job_id: str,
    detection_id: str,
) -> Tuple[Path, str]:
    """Resolve and validate ``<media_root>/crops/<job_id>/<detection_id>.jpg``.

    Returns ``(absolute_output_path, canonical_relative_key)``.
    Raises ``CvPipelineError(error_code="INVALID_PATH")`` on traversal attempts.
    """
    safe_job = _validate_segment(job_id, "job_id")
    safe_det = _validate_segment(detection_id, "detection_id")

    crops_root = (Path(media_root).resolve() / "crops").resolve()
    target = (crops_root / safe_job / f"{safe_det}.jpg").resolve()

    if not target.is_relative_to(crops_root):
        raise CvPipelineError(
            f"Resolved crop path escapes crops root: '{target}'.",
            error_code="INVALID_PATH",
        )

    relative_key = f"crops/{safe_job}/{safe_det}.jpg"
    return target, relative_key


def save_evidence_crop(
    media_root: Union[str, Path],
    job_id: str,
    detection_id: str,
    frame_image: Any,
    bbox: BoundingBox,
    waste_class: str,
    *,
    confidence: Optional[float] = None,
    padding_px: int = 16,
    jpeg_quality: int = 90,
) -> str:
    """Draw a bounding box + label overlay, crop with padding, and save as JPEG.

    Returns the canonical relative key ``crops/<job_id>/<detection_id>.jpg``.
    """
    if waste_class not in WASTE_CLASSES:
        raise ValueError(f"Invalid waste_class '{waste_class}'.")
    if padding_px < 0:
        raise ValueError(f"padding_px must be >= 0, got {padding_px}.")
    if not (1 <= jpeg_quality <= 100):
        raise ValueError(f"jpeg_quality must be in [1, 100], got {jpeg_quality}.")

    output_path, relative_key = resolve_crop_path(media_root, job_id, detection_id)

    try:
        import cv2  # type: ignore[import-not-found]
    except ImportError as exc:
        raise CvPipelineError(
            "OpenCV (cv2) is required to generate annotated JPEG crops."
        ) from exc

    if frame_image is None or not hasattr(frame_image, "shape") or len(frame_image.shape) < 2:
        raise CvPipelineError("frame_image must be a valid 2D/3D numpy image array.")

    img_h, img_w = int(frame_image.shape[0]), int(frame_image.shape[1])
    if img_h <= 0 or img_w <= 0:
        raise CvPipelineError("frame_image has empty dimensions.")

    annotated = frame_image.copy()

    bx1 = max(0, min(img_w - 1, int(math.floor(bbox.x1))))
    by1 = max(0, min(img_h - 1, int(math.floor(bbox.y1))))
    bx2 = max(bx1 + 1, min(img_w, int(math.ceil(bbox.x2))))
    by2 = max(by1 + 1, min(img_h, int(math.ceil(bbox.y2))))

    cv2.rectangle(annotated, (bx1, by1), (bx2 - 1, by2 - 1), _BBOX_COLOR_BGR, 2)

    label_text = waste_class if confidence is None else f"{waste_class} {confidence:.2f}"
    font = cv2.FONT_HERSHEY_SIMPLEX
    font_scale = 0.5
    thickness = 1
    (text_w, text_h), baseline = cv2.getTextSize(label_text, font, font_scale, thickness)

    label_x1 = bx1
    label_y2 = by1 - 4 if by1 - text_h - baseline - 6 >= 0 else min(img_h - 1, by1 + text_h + baseline + 6)
    label_y1 = max(0, label_y2 - text_h - baseline - 4)
    label_x2 = min(img_w, label_x1 + text_w + 8)

    cv2.rectangle(annotated, (label_x1, label_y1), (label_x2, label_y2), _LABEL_BG_BGR, -1)
    cv2.putText(
        annotated,
        label_text,
        (label_x1 + 4, max(text_h + 2, label_y2 - baseline - 2)),
        font,
        font_scale,
        _LABEL_FG_BGR,
        thickness,
        cv2.LINE_AA,
    )

    # Crop around the bounding box with clamped padding
    cx1 = max(0, bx1 - padding_px)
    cy1 = max(0, by1 - padding_px)
    cx2 = min(img_w, bx2 + padding_px)
    cy2 = min(img_h, by2 + padding_px)
    crop = annotated[cy1:cy2, cx1:cx2]
    if crop.size == 0:
        raise CvPipelineError("Computed evidence crop is empty.")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    ok = cv2.imwrite(str(output_path), crop, [int(cv2.IMWRITE_JPEG_QUALITY), int(jpeg_quality)])
    if not ok:
        raise CvPipelineError(f"Failed to encode JPEG crop to '{output_path}'.")

    return relative_key


def make_crop_writer(
    media_root: Union[str, Path],
    *,
    padding_px: int = 16,
    jpeg_quality: int = 90,
) -> Callable[[str, str, Any, BoundingBox, str], str]:
    """Return a ``CropWriter`` callback bound to ``media_root`` for ``run_pipeline``."""

    def _writer(
        job_id: str,
        detection_id: str,
        frame_image: Any,
        bbox: BoundingBox,
        waste_class: str,
    ) -> str:
        return save_evidence_crop(
            media_root=media_root,
            job_id=job_id,
            detection_id=detection_id,
            frame_image=frame_image,
            bbox=bbox,
            waste_class=waste_class,
            padding_px=padding_px,
            jpeg_quality=jpeg_quality,
        )

    return _writer
