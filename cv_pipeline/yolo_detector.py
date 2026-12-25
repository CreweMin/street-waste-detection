"""Replaceable real-mode YOLO detector implementing ``BaseDetector``.

Note on policy limitations:
Generic pretrained YOLO weights detect object categories only and CANNOT
guarantee exclusion of items inside bins, held by pedestrians, or displayed
in shops. Real-mode runs therefore always set ``policy_review_required=True``.
"""

from __future__ import annotations

import math
from typing import Any, Callable, Dict, List, Literal, Mapping, Optional, Tuple

from .models import BoundingBox, CvPipelineError, FrameContext, RawDetection


class DetectorUnavailableError(CvPipelineError):
    """Raised when ``ultralytics`` or configured YOLO weights are unavailable."""

    error_code: str = "INTERNAL_ERROR"


# Explicit heuristic mapping from generic COCO / raw detector labels to the
# 4 canonical MVP waste classes. Any label absent from this dict is ignored.
DEFAULT_YOLO_CLASS_MAP: Dict[str, str] = {
    "bottle": "plastic_bottle",
    "plastic_bottle": "plastic_bottle",
    "plastic bottle": "plastic_bottle",
    "cardboard": "cardboard",
    "box": "cardboard",
    "carton": "cardboard",
    "plastic_bag": "plastic_bag",
    "plastic bag": "plastic_bag",
    # Heuristic: generic COCO lacks a dedicated plastic_bag class.
    "handbag": "plastic_bag",
    "cup": "other_litter",
    "wine glass": "other_litter",
    "can": "other_litter",
    "trash": "other_litter",
    "litter": "other_litter",
    "other_litter": "other_litter",
}


class YoloDetector:
    """Lazy-loading Ultralytics YOLO detector implementing ``BaseDetector``.

    Never silently falls back to ``MockDetector`` if ``ultralytics`` or model
    weights cannot be loaded.
    """

    mode: Literal["mock", "real"] = "real"

    def __init__(
        self,
        *,
        model_name: str = "yolov8n",
        model_version: str = "8.0.0",
        weights_path: str = "yolov8n.pt",
        confidence_threshold: float = 0.35,
        class_map: Optional[Mapping[str, str]] = None,
        model_loader: Optional[Callable[[], Any]] = None,
    ) -> None:
        if not (0.0 <= confidence_threshold <= 1.0) or not math.isfinite(confidence_threshold):
            raise ValueError(
                f"confidence_threshold must be finite and in [0.0, 1.0], got {confidence_threshold}."
            )
        self.model_name = model_name
        self.model_version = model_version
        self.weights_path = weights_path
        self.confidence_threshold = float(confidence_threshold)
        self.class_map: Dict[str, str] = {
            k.strip().lower(): v for k, v in (DEFAULT_YOLO_CLASS_MAP if class_map is None else class_map).items()
        }
        self._model_loader = model_loader
        self._model: Any = None

    def load(self) -> Any:
        """Lazy-load the underlying YOLO model (or injected ``model_loader``)."""
        if self._model is not None:
            return self._model

        if self._model_loader is not None:
            self._model = self._model_loader()
            return self._model

        try:
            from ultralytics import YOLO  # type: ignore[import-not-found]
        except ImportError as exc:
            raise DetectorUnavailableError(
                "Real detection mode requires 'ultralytics', which is not installed. "
                "Install ultralytics and provide valid YOLO weights, or explicitly run in 'mock' mode."
            ) from exc

        try:
            self._model = YOLO(self.weights_path)
        except Exception as exc:
            raise DetectorUnavailableError(
                f"Failed to load YOLO weights from '{self.weights_path}': {exc}"
            ) from exc
        return self._model

    def _extract_candidates(self, results: Any) -> List[Tuple[str, float, float, float, float, float]]:
        """Normalize Ultralytics results or simple injected dicts to raw tuples.

        Returns list of ``(label, confidence, x1, y1, x2, y2)``.
        """
        candidates: List[Tuple[str, float, float, float, float, float]] = []
        if not results:
            return candidates

        for res in results:
            if isinstance(res, Mapping):
                label = str(res["label"])
                conf = float(res["confidence"])
                x1, y1, x2, y2 = (float(v) for v in res["bbox"])
                candidates.append((label, conf, x1, y1, x2, y2))
                continue

            names = getattr(res, "names", {}) or {}
            boxes = getattr(res, "boxes", None)
            if boxes is None:
                continue
            for box in boxes:
                cls_val = box.cls[0]
                cls_idx = int(cls_val.item() if hasattr(cls_val, "item") else cls_val)
                label = str(names.get(cls_idx, cls_idx))

                conf_val = box.conf[0]
                conf = float(conf_val.item() if hasattr(conf_val, "item") else conf_val)

                coords = box.xyxy[0]
                if hasattr(coords, "tolist"):
                    x1, y1, x2, y2 = (float(v) for v in coords.tolist())
                else:
                    x1, y1, x2, y2 = (float(v) for v in coords)
                candidates.append((label, conf, x1, y1, x2, y2))

        return candidates

    def detect(self, frame_image: Any, context: FrameContext) -> List[RawDetection]:
        """Run YOLO inference on a frame and map labels to canonical MVP classes."""
        del context
        model = self.load()
        raw_results = model(frame_image)

        detections: List[RawDetection] = []
        for label, conf, x1, y1, x2, y2 in self._extract_candidates(raw_results):
            if conf < self.confidence_threshold:
                continue
            mapped_class = self.class_map.get(label.strip().lower())
            if mapped_class is None:
                continue  # Ignore unmapped raw classes explicitly.
            detections.append(
                RawDetection(
                    waste_class=mapped_class,
                    confidence=conf,
                    bbox=BoundingBox(
                        x1=max(0.0, x1),
                        y1=max(0.0, y1),
                        x2=max(0.0, x2),
                        y2=max(0.0, y2),
                    ),
                )
            )
        return detections
