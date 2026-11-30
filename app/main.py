from fastapi import FastAPI

from app.repositories.device_repository import InMemoryDeviceRepository
from app.routes.alerts import create_alerts_router
from app.routes.devices import create_devices_router
from app.routes.health import create_health_router
from app.services.device_service import DeviceService


def create_app() -> FastAPI:
    app = FastAPI(title="NetPulse API")
    repository = InMemoryDeviceRepository()
    device_service = DeviceService(repository)
    app.include_router(create_devices_router(device_service), prefix="/devices", tags=["devices"])
    app.include_router(create_alerts_router(repository), tags=["alerts"])
    app.include_router(create_health_router(), tags=["health"])
    return app


app = create_app()