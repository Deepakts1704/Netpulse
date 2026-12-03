from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, Query, status

from app.dependencies import get_device_service
from app.models import DeviceCreate, DeviceResponse, DeviceStatus, DeviceSummary, DeviceType, StatusUpdate
from app.services.device_service import DeviceService
from app.services.probe import simulate_device_probe


logger = structlog.get_logger("netpulse.devices")


def create_devices_router() -> APIRouter:
    router = APIRouter()

    @router.post(
        "",
        response_model=DeviceResponse,
        status_code=status.HTTP_201_CREATED,
        responses={409: {"description": "A device with this device_id already exists."}},
    )
    def create_device(
        payload: DeviceCreate,
        service: DeviceService = Depends(get_device_service, scope="function"),
    ) -> DeviceResponse:
        logger.info("device_registration_requested", device_id=str(payload.device_id))
        return service.register(payload)

    @router.get("", response_model=list[DeviceResponse])
    def list_devices(
        status_filter: DeviceStatus | None = Query(default=None, alias="status"),
        device_type: DeviceType | None = Query(default=None),
        search: str | None = Query(default=None, min_length=1),
        limit: int | None = Query(default=None, ge=1, le=100),
        offset: int | None = Query(default=None, ge=0),
        service: DeviceService = Depends(get_device_service, scope="function"),
    ) -> list[DeviceResponse]:
        return service.list(
            status=status_filter,
            device_type=device_type,
            search=search,
            limit=limit,
            offset=offset,
        )

    @router.get("/summary", response_model=DeviceSummary)
    def get_device_summary(
        service: DeviceService = Depends(get_device_service, scope="function"),
    ) -> DeviceSummary:
        return service.get_device_summary()

    @router.get(
        "/{device_id}/probe",
        responses={404: {"description": "Device was not found."}},
    )
    async def probe_device(
        device_id: UUID,
        service: DeviceService = Depends(get_device_service, scope="function"),
    ) -> dict[str, str | bool]:
        service.get_device(device_id)
        return await simulate_device_probe(str(device_id))

    @router.get(
        "/{device_id}",
        response_model=DeviceResponse,
        responses={404: {"description": "Device was not found."}},
    )
    def get_device(
        device_id: UUID,
        service: DeviceService = Depends(get_device_service, scope="function"),
    ) -> DeviceResponse:
        return service.get_device(device_id)

    @router.patch(
        "/{device_id}/status",
        response_model=DeviceResponse,
        responses={404: {"description": "Device was not found."}},
    )
    def update_device(
        device_id: UUID,
        payload: StatusUpdate,
        service: DeviceService = Depends(get_device_service, scope="function"),
    ) -> DeviceResponse:
        return service.update_status(device_id, payload.status)

    return router