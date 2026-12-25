"""Cleanup task lifecycle transition rules and query parsing helpers."""

from datetime import datetime, timezone
import math
from typing import Any, Dict, FrozenSet, Optional, Tuple

from app.errors import (
    INVALID_PATH,
    INVALID_TASK_TRANSITION,
    AppError,
)


# Canonical transitions matching contracts/taxonomy.json
TASK_TRANSITIONS: Dict[str, FrozenSet[str]] = {
    "OPEN": frozenset({"IN_PROGRESS", "RESOLVED", "DISMISSED"}),
    "IN_PROGRESS": frozenset({"RESOLVED", "DISMISSED", "OPEN"}),
    "RESOLVED": frozenset({"OPEN"}),
    "DISMISSED": frozenset({"OPEN"}),
}

VALID_TASK_STATUSES: FrozenSet[str] = frozenset(TASK_TRANSITIONS.keys())
ACTIVE_TASK_STATUSES_FOR_DEDUP: FrozenSet[str] = frozenset({"OPEN", "IN_PROGRESS"})


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def validate_task_transition(current_status: str, target_status: str) -> None:
    """Validate a cleanup task status transition against contracts/taxonomy.json."""
    allowed = TASK_TRANSITIONS.get(current_status)
    if allowed is None:
        raise AppError(
            status_code=409,
            code=INVALID_TASK_TRANSITION,
            message=f"Unknown current task status '{current_status}'.",
            details={"current_status": current_status, "target_status": target_status},
        )
    if target_status not in allowed:
        raise AppError(
            status_code=409,
            code=INVALID_TASK_TRANSITION,
            message=(
                f"Invalid task status transition: '{current_status}' -> '{target_status}'."
            ),
            details={
                "current_status": current_status,
                "target_status": target_status,
                "allowed_transitions": sorted(allowed),
            },
        )


def parse_bbox_param(bbox: str) -> Tuple[float, float, float, float]:
    """Parse query param `bbox=min_lon,min_lat,max_lon,max_lat`."""
    parts = [p.strip() for p in bbox.split(",")]
    if len(parts) != 4:
        raise AppError(
            status_code=400,
            code=INVALID_PATH,
            message="Invalid 'bbox' parameter. Expected 'min_lon,min_lat,max_lon,max_lat'.",
            details={"bbox": bbox},
        )
    try:
        min_lon, min_lat, max_lon, max_lat = (float(p) for p in parts)
    except ValueError as exc:
        raise AppError(
            status_code=400,
            code=INVALID_PATH,
            message="Invalid 'bbox' parameter: coordinates must be valid numbers.",
            details={"bbox": bbox},
        ) from exc

    if not all(math.isfinite(v) for v in (min_lon, min_lat, max_lon, max_lat)):
        raise AppError(
            status_code=400,
            code=INVALID_PATH,
            message="Invalid 'bbox' parameter: coordinates must be finite.",
            details={"bbox": bbox},
        )
    if not (-180.0 <= min_lon <= 180.0 and -180.0 <= max_lon <= 180.0):
        raise AppError(
            status_code=400,
            code=INVALID_PATH,
            message="Invalid 'bbox' longitude range. Must be between -180 and 180.",
            details={"bbox": bbox},
        )
    if not (-90.0 <= min_lat <= 90.0 and -90.0 <= max_lat <= 90.0):
        raise AppError(
            status_code=400,
            code=INVALID_PATH,
            message="Invalid 'bbox' latitude range. Must be between -90 and 90.",
            details={"bbox": bbox},
        )
    if min_lon > max_lon or min_lat > max_lat:
        raise AppError(
            status_code=400,
            code=INVALID_PATH,
            message="Invalid 'bbox' bounds: min must be less than or equal to max.",
            details={"bbox": bbox},
        )
    return min_lon, min_lat, max_lon, max_lat


def apply_task_update(
    task: Any,
    new_status: Optional[str] = None,
    notes_provided: bool = False,
    notes: Optional[str] = None,
) -> Any:
    """Validate and apply status and/or notes updates to a CleanupTask model object."""
    changed = False
    if new_status is not None and new_status != task.status:
        validate_task_transition(task.status, new_status)
        task.status = new_status
        changed = True
    if notes_provided:
        task.notes = notes
        changed = True
    if changed:
        task.updated_at = _utc_now_iso()
    return task
