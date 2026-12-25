"""Uniform API error codes, exception class, and envelope builder."""

from typing import Any, Dict, Optional
import uuid


INVALID_FILE_TYPE = "INVALID_FILE_TYPE"
INVALID_GPS_CSV = "INVALID_GPS_CSV"
INVALID_PATH = "INVALID_PATH"
RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
INVALID_JOB_STATE = "INVALID_JOB_STATE"
INVALID_TASK_TRANSITION = "INVALID_TASK_TRANSITION"
FILE_TOO_LARGE = "FILE_TOO_LARGE"
MISSING_VIDEO_START_TIME = "MISSING_VIDEO_START_TIME"
GPS_TIMELINE_MISMATCH = "GPS_TIMELINE_MISMATCH"
PROCESS_RESTARTED = "PROCESS_RESTARTED"
INTERNAL_ERROR = "INTERNAL_ERROR"

VALID_ERROR_CODES = frozenset(
    {
        INVALID_FILE_TYPE,
        INVALID_GPS_CSV,
        INVALID_PATH,
        RESOURCE_NOT_FOUND,
        INVALID_JOB_STATE,
        INVALID_TASK_TRANSITION,
        FILE_TOO_LARGE,
        MISSING_VIDEO_START_TIME,
        GPS_TIMELINE_MISMATCH,
        PROCESS_RESTARTED,
        INTERNAL_ERROR,
    }
)


class AppError(Exception):
    """Domain/API error that maps directly to the contract error envelope."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code if code in VALID_ERROR_CODES else INTERNAL_ERROR
        self.message = message
        self.details = details if details is not None else {}


def generate_request_id() -> str:
    """Generate a compact request correlation ID."""
    return f"req_{uuid.uuid4().hex[:12]}"


def build_error_payload(
    code: str,
    message: str,
    details: Optional[Dict[str, Any]] = None,
    request_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Build JSON payload matching contracts/schemas/error_response.schema.json."""
    safe_code = code if code in VALID_ERROR_CODES else INTERNAL_ERROR
    return {
        "error": {
            "code": safe_code,
            "message": message or "An unexpected error occurred.",
            "details": details if isinstance(details, dict) else {},
            "request_id": request_id or generate_request_id(),
        }
    }
