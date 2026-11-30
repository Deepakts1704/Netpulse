from fastapi import APIRouter

from app.models import AlertResponse
from app.repositories.device_repository import InMemoryDeviceRepository


def create_alerts_router(repository: InMemoryDeviceRepository) -> APIRouter:
    router = APIRouter()

    @router.get("/alerts", response_model=list[AlertResponse])
    def list_alerts() -> list[AlertResponse]:
        return repository.list_alerts()

    return router