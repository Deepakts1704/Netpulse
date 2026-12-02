import re
from contextlib import asynccontextmanager
from time import perf_counter
from uuid import uuid4

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.db.database import Base, engine
import app.db.models  # Registers ORM rows with Base.metadata.
from app.logging_config import configure_logging
from app.routes.alerts import create_alerts_router
from app.routes.devices import create_devices_router
from app.routes.health import create_health_router
from app.services.device_service import DeviceAlreadyExistsError, DeviceNotFoundError


logger = structlog.get_logger("netpulse.requests")


def _request_path(request: Request) -> str:
    path = request.url.path
    route = request.scope.get("route")
    template = getattr(route, "path_format", None)
    pattern = getattr(route, "path_regex", None)
    if template and pattern:
        for index, character in enumerate(path):
            if character == "/" and pattern.fullmatch(path[index:]):
                return path[:index] + template
    return path


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    Base.metadata.create_all(bind=engine)
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="NetPulse API", lifespan=lifespan)

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        structlog.contextvars.clear_contextvars()
        started_at = perf_counter()
        header_value = request.headers.get("X-Request-ID", "")
        request_id = (
            header_value
            if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", header_value)
            else uuid4().hex
        )
        structlog.contextvars.bind_contextvars(request_id=request_id)
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = request_id
            return response
        except Exception as error:
            logger.exception("request_failed", error_type=type(error).__name__)
            raise
        finally:
            try:
                logger.info(
                    "request_completed",
                    method=request.method,
                    path=_request_path(request),
                    status_code=status_code,
                    duration_ms=(perf_counter() - started_at) * 1000,
                )
            finally:
                structlog.contextvars.clear_contextvars()

    @app.exception_handler(DeviceAlreadyExistsError)
    async def handle_device_already_exists(
        request: Request, error: DeviceAlreadyExistsError
    ) -> JSONResponse:
        logger.warning(
            "device_domain_error", error_type=type(error).__name__, device_id=str(error.device_id)
        )
        return JSONResponse(status_code=409, content={"detail": str(error)})

    @app.exception_handler(DeviceNotFoundError)
    async def handle_device_not_found(
        request: Request, error: DeviceNotFoundError
    ) -> JSONResponse:
        logger.warning(
            "device_domain_error", error_type=type(error).__name__, device_id=str(error.device_id)
        )
        return JSONResponse(status_code=404, content={"detail": str(error)})

    app.include_router(create_devices_router(), prefix="/devices", tags=["devices"])
    app.include_router(create_alerts_router(), tags=["alerts"])
    app.include_router(create_health_router(), tags=["health"])
    return app


app = create_app()