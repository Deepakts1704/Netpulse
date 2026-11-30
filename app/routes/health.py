from fastapi import APIRouter, Depends

from app.db.database import get_session
from app.models import HealthResponse


def create_health_router() -> APIRouter:
    router = APIRouter()

    @router.get("/health", response_model=HealthResponse)
    def health_check(
        _session=Depends(get_session, scope="function"),
    ) -> HealthResponse:
        return HealthResponse(status="ok")

    return router