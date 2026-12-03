from uuid import UUID

import structlog

from app.events import create_offline_alert
from app.models import DeviceCreate, DeviceResponse, DeviceStatus, DeviceSummary, DeviceType
from app.repositories.contracts import DeviceRepository


logger = structlog.get_logger("netpulse.devices")
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100


class DeviceAlreadyExistsError(Exception):
    def __init__(self, device_id: UUID) -> None:
        self.device_id = device_id
        super().__init__(f"Device {device_id} already exists")


class DeviceNotFoundError(Exception):
    def __init__(self, device_id: UUID) -> None:
        self.device_id = device_id
        super().__init__(f"Device {device_id} not found")


class DeviceService:
    def __init__(self, repository: DeviceRepository) -> None:
        self._repository = repository

    def register(self, payload: DeviceCreate) -> DeviceResponse:
        if self._repository.get_device(payload.device_id) is not None:
            raise DeviceAlreadyExistsError(payload.device_id)
        device = self._repository.add_device(payload)
        logger.info("device_registered", device_id=str(device.device_id))
        return device

    def list(
        self,
        status: DeviceStatus | None = None,
        device_type: DeviceType | None = None,
        search: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> list[DeviceResponse]:
        devices = self._repository.list_devices()
        if status is not None:
            devices = [device for device in devices if device.status == status]
        if device_type is not None:
            devices = [device for device in devices if device.device_type == device_type]
        if search:
            query = search.casefold()
            devices = [device for device in devices if query in device.name.casefold()]

        devices.sort(key=lambda device: str(device.device_id))
        if offset is None and limit is None:
            return devices

        start = offset or 0
        page_size = limit if limit is not None else DEFAULT_PAGE_SIZE
        return devices[start : start + page_size]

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
            raise DeviceNotFoundError(device_id)
        return device

    def update_status(self, device_id: UUID, new_status: DeviceStatus) -> DeviceResponse:
        current_device = self._repository.get_device(device_id)
        if current_device is None:
            raise DeviceNotFoundError(device_id)

        device = self._repository.update_status(device_id, new_status)
        if device is None:
            raise DeviceNotFoundError(device_id)
        offline_transition = (
            current_device.status == DeviceStatus.ONLINE
            and new_status == DeviceStatus.OFFLINE
        )
        if offline_transition:
            create_offline_alert(self._repository, device_id)
        if current_device.status != device.status:
            logger.info("device_status_changed", device_id=str(device_id))
        if offline_transition:
            logger.info("offline_alert_created", device_id=str(device_id))
        return device
