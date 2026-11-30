from uuid import UUID

from app.events import create_offline_alert
from app.models import DeviceCreate, DeviceResponse, DeviceStatus, DeviceSummary
from app.repositories.contracts import DeviceRepository


class DeviceAlreadyExistsError(Exception):
    pass


class DeviceNotFoundError(Exception):
    pass


class DeviceService:
    def __init__(self, repository: DeviceRepository) -> None:
        self._repository = repository

    def register(self, payload: DeviceCreate) -> DeviceResponse:
        if self._repository.get_device(payload.device_id) is not None:
            raise DeviceAlreadyExistsError(f"Device {payload.device_id} already exists")
        return self._repository.add_device(payload)

    def list(self) -> list[DeviceResponse]:
        return self._repository.list_devices()

    def get_device_summary(self) -> DeviceSummary:
        devices = self._repository.list_devices()
        status_counts = {
            DeviceStatus.ONLINE: 0,
            DeviceStatus.OFFLINE: 0,
        }
        device_types: set[str] = set()

        for device in devices:
            status_counts[device.status] += 1
            device_types.add(device.device_type.value)

        return DeviceSummary(
            total_devices=len(devices),
            online_count=status_counts[DeviceStatus.ONLINE],
            offline_count=status_counts[DeviceStatus.OFFLINE],
            device_types=sorted(device_types),
        )

    def get_device(self, device_id: UUID) -> DeviceResponse:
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
