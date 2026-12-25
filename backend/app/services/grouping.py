"""Best-effort spatial candidate cleanup task grouping (10m Haversine heuristic).

Explicit limitation: simple spatial radius grouping does NOT guarantee zero
duplicates (GPS noise, camera-to-object offset, or opposite-lane passes can
still cause false merges or false splits).
"""

from datetime import datetime, timezone
import math
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.services.tasks import ACTIVE_TASK_STATUSES_FOR_DEDUP


EARTH_RADIUS_METERS = 6_371_000.0
MATCHED_GPS_STATUSES = frozenset({"exact", "interpolated"})


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def haversine_distance_meters(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> float:
    """Compute great-circle distance in meters between two WGS84 coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return EARTH_RADIUS_METERS * c


def assign_cleanup_task(
    existing_tasks: List[Any],
    *,
    detection_id: str,
    waste_class: str,
    confidence: float,
    frame_utc: str,
    latitude: Optional[float],
    longitude: Optional[float],
    gps_match_status: str,
    is_synthetic_gps: bool,
    detection_mode: str,
    is_mock: bool,
    dedup_radius_meters: float = 10.0,
    task_factory: Optional[Callable[..., Any]] = None,
    confidence_by_detection_id: Optional[Dict[str, float]] = None,
) -> Tuple[Optional[Any], bool]:
    """Attach a matched detection to an active nearby task, or create a new OPEN task.

    Rules:
    - Ignores detections without valid GPS (`unmatched` or null lat/lon).
    - Considers ONLY tasks with `status in ("OPEN", "IN_PROGRESS")`.
    - Matches `primary_class == waste_class` AND identical `detection_mode` / `is_mock`
      so mock and real detections are never mixed into the same task.
    - Never auto-merges into `RESOLVED` or `DISMISSED` tasks.

    Returns:
        (task_or_none, created_new_bool)
    """
    if (
        gps_match_status not in MATCHED_GPS_STATUSES
        or latitude is None
        or longitude is None
    ):
        return None, False

    best_task: Optional[Any] = None
    best_distance: float = float("inf")

    for task in existing_tasks:
        if task.status not in ACTIVE_TASK_STATUSES_FOR_DEDUP:
            continue
        if task.primary_class != waste_class:
            continue
        if task.detection_mode != detection_mode or bool(task.is_mock) != bool(is_mock):
            continue
        dist = haversine_distance_meters(latitude, longitude, task.latitude, task.longitude)
        if dist <= dedup_radius_meters and dist < best_distance:
            best_task = task
            best_distance = dist

    now = _utc_now_iso()
    if best_task is not None:
        best_task.detection_count += 1
        if frame_utc < best_task.first_seen_utc:
            best_task.first_seen_utc = frame_utc
        if frame_utc > best_task.last_seen_utc:
            best_task.last_seen_utc = frame_utc

        rep_id = best_task.representative_detection_id
        if rep_id is None:
            best_task.representative_detection_id = detection_id
        elif confidence_by_detection_id is not None:
            rep_conf = confidence_by_detection_id.get(rep_id, -1.0)
            if confidence > rep_conf:
                best_task.representative_detection_id = detection_id

        best_task.updated_at = now
        if confidence_by_detection_id is not None:
            confidence_by_detection_id[detection_id] = confidence
        return best_task, False

    if task_factory is None:
        from app.db.models import CleanupTask

        def _default_factory(**kwargs: Any) -> CleanupTask:
            return CleanupTask(**kwargs)

        factory: Callable[..., Any] = _default_factory
    else:
        factory = task_factory

    new_task = factory(
        primary_class=waste_class,
        status="OPEN",
        latitude=latitude,
        longitude=longitude,
        is_synthetic_gps=is_synthetic_gps,
        is_mock=is_mock,
        detection_mode=detection_mode,
        detection_count=1,
        representative_detection_id=detection_id,
        first_seen_utc=frame_utc,
        last_seen_utc=frame_utc,
        created_at=now,
        updated_at=now,
    )
    existing_tasks.append(new_task)
    if confidence_by_detection_id is not None:
        confidence_by_detection_id[detection_id] = confidence
    return new_task, True
