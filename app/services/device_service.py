from uuid import UUID

from app.events import create_offline_alert
from app.models import DeviceCreate, DeviceResponse, DeviceStatus
from app.repositories.device_repository import InMemoryDeviceRepository


class DeviceAlreadyExistsError(Exception):
    pass


class DeviceNotFoundError(Exception):
    pass


class DeviceService:
    def __init__(self, repository: InMemoryDeviceRepository) -> None:
        self._repository = repository

    def register(self, payload: DeviceCreate) -> DeviceResponse:
        if self._repository.get_device(payload.device_id) is not None:
            raise DeviceAlreadyExistsError(f"Device {payload.device_id} already exists")
        return self._repository.add_device(payload)

    def list(self) -> list[DeviceResponse]:
        return self._repository.list_devices()

    def get(self, device_id: UUID) -> DeviceResponse:
        device = self._repository.get_device(device_id)
        if device is None:
            raise DeviceNotFoundError(f"Device {device_id} not found")
        return device

    def update_status(self, device_id: UUID, new_status: DeviceStatus) -> DeviceResponse:
        current_device = self._repository.get_device(device_id)
        if current_device is None:
            raise DeviceNotFoundError(f"Device {device_id} not found")

        device = self._repository.update_status(device_id, new_status)
        if device is None:
            raise DeviceNotFoundError(f"Device {device_id} not found")
        if current_device.status == DeviceStatus.ONLINE and new_status == DeviceStatus.OFFLINE:
            create_offline_alert(self._repository, device_id)
        return device
