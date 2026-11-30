from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.db.database import Base, engine
import app.db.models  # Registers ORM rows with Base.metadata.
from app.routes.alerts import create_alerts_router
from app.routes.devices import create_devices_router
from app.routes.health import create_health_router
from app.services.device_service import DeviceAlreadyExistsError, DeviceNotFoundError


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="NetPulse API", lifespan=lifespan)

    @app.exception_handler(DeviceAlreadyExistsError)
    async def handle_device_already_exists(
        request: Request, error: DeviceAlreadyExistsError
    ) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(error)})

    @app.exception_handler(DeviceNotFoundError)
    async def handle_device_not_found(
        request: Request, error: DeviceNotFoundError
    ) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(error)})

    app.include_router(create_devices_router(), prefix="/devices", tags=["devices"])
    app.include_router(create_alerts_router(), tags=["alerts"])
    app.include_router(create_health_router(), tags=["health"])
    return app


app = create_app()