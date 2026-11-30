from datetime import timedelta
from uuid import UUID, uuid4

import pytest

from app.models import DeviceCreate, DeviceStatus, DeviceType
from app.repositories.device_repository import InMemoryDeviceRepository
from app.services.device_service import (
    DeviceAlreadyExistsError,
    DeviceNotFoundError,
    DeviceService,
)


@pytest.fixture
def service_and_repository() -> tuple[DeviceService, InMemoryDeviceRepository]:
    repository = InMemoryDeviceRepository()
    return DeviceService(repository), repository


def make_device(
    device_id: UUID | None = None,
    status: DeviceStatus = DeviceStatus.ONLINE,
    device_type: DeviceType = DeviceType.ROUTER,
) -> DeviceCreate:
    return DeviceCreate(
        device_id=device_id or uuid4(),
        name="edge-router",
        device_type=device_type,
        ip_address="192.168.1.1",
        status=status,
    )


def test_register_stores_and_returns_device(
    service_and_repository: tuple[DeviceService, InMemoryDeviceRepository],
) -> None:
    service, repository = service_and_repository
    payload = make_device()

    registered = service.register(payload)

    assert registered.device_id == payload.device_id
    assert service.get_device(payload.device_id) == registered
    assert service.list() == [registered]
    assert repository.list_alerts() == []


def test_register_raises_for_duplicate_device_id(
    service_and_repository: tuple[DeviceService, InMemoryDeviceRepository],
) -> None:
    service, _ = service_and_repository
    payload = make_device()
    service.register(payload)

    with pytest.raises(DeviceAlreadyExistsError):
        service.register(payload)


def test_get_and_update_status_raise_for_missing_device(
    service_and_repository: tuple[DeviceService, InMemoryDeviceRepository],
) -> None:
    service, _ = service_and_repository
    missing_id = uuid4()

    with pytest.raises(DeviceNotFoundError):
        service.get_device(missing_id)
    with pytest.raises(DeviceNotFoundError):
        service.update_status(missing_id, DeviceStatus.OFFLINE)


def test_initial_offline_registration_does_not_create_alert(
    service_and_repository: tuple[DeviceService, InMemoryDeviceRepository],
) -> None:
    service, repository = service_and_repository

    registered = service.register(make_device(status=DeviceStatus.OFFLINE))

    assert registered.status == DeviceStatus.OFFLINE
    assert repository.list_alerts() == []


def test_online_to_offline_transition_creates_one_utc_alert(
    service_and_repository: tuple[DeviceService, InMemoryDeviceRepository],
) -> None:
    service, repository = service_and_repository
    registered = service.register(make_device())

    service.update_status(registered.device_id, DeviceStatus.OFFLINE)
    alerts = repository.list_alerts()

    assert len(alerts) == 1
    assert alerts[0].device_id == registered.device_id
    assert "went offline" in alerts[0].message
    assert alerts[0].timestamp.utcoffset() == timedelta(0)


def test_repeated_offline_update_does_not_create_another_alert(
    service_and_repository: tuple[DeviceService, InMemoryDeviceRepository],
) -> None:
    service, repository = service_and_repository
    registered = service.register(make_device())

    service.update_status(registered.device_id, DeviceStatus.OFFLINE)
    service.update_status(registered.device_id, DeviceStatus.OFFLINE)

    assert len(repository.list_alerts()) == 1


def test_device_summary_counts_and_sorts_unique_types(
    service_and_repository: tuple[DeviceService, InMemoryDeviceRepository],
) -> None:
    service, _ = service_and_repository
    service.register(make_device(device_type=DeviceType.SERVER))
    service.register(make_device(device_type=DeviceType.ROUTER))
    service.register(make_device(status=DeviceStatus.OFFLINE, device_type=DeviceType.SERVER))

    summary = service.get_device_summary()

    assert summary.total_devices == 3
    assert summary.online_count == 2
    assert summary.offline_count == 1
    assert summary.device_types == ["router", "server"]


def test_empty_device_summary(
    service_and_repository: tuple[DeviceService, InMemoryDeviceRepository],
) -> None:
    service, _ = service_and_repository

    summary = service.get_device_summary()

    assert summary.total_devices == 0
    assert summary.online_count == 0
    assert summary.offline_count == 0
    assert summary.device_types == []