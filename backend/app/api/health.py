"""Health check endpoint."""

from fastapi import APIRouter, Request

from app.schemas import HealthResponse
from app.storage.local import LocalMediaStorage


router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse)
def get_health(request: Request) -> HealthResponse:
    """Return service health, database type, and storage readiness."""
    storage: LocalMediaStorage = request.app.state.storage
    return HealthResponse(
        status="ok",
        database="sqlite",
        storage_ready=storage.is_ready(),
    )
