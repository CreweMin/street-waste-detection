"""Deterministic mock detector implementing ``BaseDetector``."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, Sequence

from .models import BoundingBox, FrameContext, RawDetection

DEFAULT_MOCK_SCHEDULE: Dict[int, List[RawDetection]] = {
    0: [
        RawDetection(
            waste_class="plastic_bottle",
            confidence=0.91,
            bbox=BoundingBox(x1=120.0, y1=180.0, x2=175.0, y2=265.0),
        ),
    ],
    2: [
        RawDetection(
            waste_class="cardboard",
            confidence=0.84,
            bbox=BoundingBox(x1=240.0, y1=210.0, x2=380.0, y2=310.0),
        ),
    ],
    4: [
        RawDetection(
            waste_class="plastic_bag",
            confidence=0.78,
            bbox=BoundingBox(x1=80.0, y1=250.0, x2=160.0, y2=330.0),
        ),
    ],
    6: [
        RawDetection(
            waste_class="other_litter",
            confidence=0.67,
            bbox=BoundingBox(x1=310.0, y1=260.0, x2=365.0, y2=315.0),
        ),
    ],
}


class MockDetector:
    """Deterministic mock detector for development and automated testing.

    Always identifies itself with ``mode="mock"``, ``model_name="mock-detector"``,
    and ``model_version="1.0.0"`` so downstream modules preserve mock provenance.
    """

    mode: Literal["mock", "real"] = "mock"
    model_name: str = "mock-detector"
    model_version: str = "1.0.0"

    def __init__(
        self,
        schedule: Optional[Dict[int, Sequence[RawDetection]]] = None,
    ) -> None:
        source = DEFAULT_MOCK_SCHEDULE if schedule is None else schedule
        self._schedule: Dict[int, List[RawDetection]] = {
            int(frame_idx): list(items) for frame_idx, items in source.items()
        }

    def detect(self, frame_image: Any, context: FrameContext) -> List[RawDetection]:
        """Return deterministic detections keyed strictly by ``context.frame_index``."""
        del frame_image  # Mock detector is intentionally independent of pixel content.
        return list(self._schedule.get(context.frame_index, []))
