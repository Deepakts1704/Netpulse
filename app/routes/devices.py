from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from app.models import DeviceCreate, DeviceResponse, StatusUpdate
from app.services.device_service import (
    DeviceAlreadyExistsError,
    DeviceNotFoundError,
    DeviceService,
)


def create_devices_router(service: DeviceService) -> APIRouter:
    router = APIRouter()

    @router.post(
        "",
        response_model=DeviceResponse,
        status_code=status.HTTP_201_CREATED,
        responses={409: {"description": "A device with this device_id already exists."}},
    )
    def create_device(payload: DeviceCreate) -> DeviceResponse:
        try:
            return service.register(payload)
        except DeviceAlreadyExistsError as error:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error

    @router.get("", response_model=list[DeviceResponse])
    def list_devices() -> list[DeviceResponse]:
        return service.list()

    @router.get(
        "/{device_id}",
        response_model=DeviceResponse,
        responses={404: {"description": "Device was not found."}},
    )
    def get_device(device_id: UUID) -> DeviceResponse:
        try:
            return service.get(device_id)
        except DeviceNotFoundError as error:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error

    @router.patch(
        "/{device_id}/status",
        response_model=DeviceResponse,
        responses={404: {"description": "Device was not found."}},
    )
    def update_device(device_id: UUID, payload: StatusUpdate) -> DeviceResponse:
        try:
            return service.update_status(device_id, payload.status)
        except DeviceNotFoundError as error:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error

    return router