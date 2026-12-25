"""Replaceable detector protocol ensuring mock and real mode parity."""

from __future__ import annotations

from typing import Any, List, Literal, Protocol, runtime_checkable

from .models import FrameContext, RawDetection


@runtime_checkable
class BaseDetector(Protocol):
    """Protocol implemented by both ``MockDetector`` and future ``YoloDetector``."""

    mode: Literal["mock", "real"]
    model_name: str
    model_version: str

    def detect(self, frame_image: Any, context: FrameContext) -> List[RawDetection]:
        """Run object detection on a single sampled frame."""
        ...
