from uuid import UUID

from fastapi import APIRouter, status

from app.models import DeviceCreate, DeviceResponse, DeviceSummary, StatusUpdate
from app.services.device_service import DeviceService
from app.services.probe import simulate_device_probe


def create_devices_router(service: DeviceService) -> APIRouter:
    router = APIRouter()

    @router.post(
        "",
        response_model=DeviceResponse,
        status_code=status.HTTP_201_CREATED,
        responses={409: {"description": "A device with this device_id already exists."}},
    )
    def create_device(payload: DeviceCreate) -> DeviceResponse:
        return service.register(payload)

    @router.get("", response_model=list[DeviceResponse])
    def list_devices() -> list[DeviceResponse]:
        return service.list()

    @router.get("/summary", response_model=DeviceSummary)
    def get_device_summary() -> DeviceSummary:
        return service.get_device_summary()

    @router.get(
        "/{device_id}/probe",
        responses={404: {"description": "Device was not found."}},
    )
    async def probe_device(device_id: UUID) -> dict[str, str | bool]:
        service.get_device(device_id)
        return await simulate_device_probe(str(device_id))

    @router.get(
        "/{device_id}",
        response_model=DeviceResponse,
        responses={404: {"description": "Device was not found."}},
    )
    def get_device(device_id: UUID) -> DeviceResponse:
        return service.get_device(device_id)

    @router.patch(
        "/{device_id}/status",
        response_model=DeviceResponse,
        responses={404: {"description": "Device was not found."}},
    )
    def update_device(device_id: UUID, payload: StatusUpdate) -> DeviceResponse:
        return service.update_status(device_id, payload.status)

    return router