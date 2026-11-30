from datetime import datetime
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.db import database
from app.db.database import Base
from app.db.models import AlertRow, DeviceRow
from app.models import AlertResponse, DeviceCreate, DeviceStatus, DeviceType
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository
from app.services.device_service import (
    DeviceAlreadyExistsError,
    DeviceNotFoundError,
    DeviceService,
)


@pytest.fixture
def temporary_session_factory(tmp_path: Path):
    database_path = tmp_path / "netpulse-test.db"
    engine = create_engine(
        f"sqlite:///{database_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()


@pytest.fixture
def repository(temporary_session_factory):
    with temporary_session_factory() as session:
        yield SQLAlchemyDeviceRepository(session)
        session.rollback()


def test_sqlalchemy_repository_implements_device_and_alert_methods(
    repository: SQLAlchemyDeviceRepository,
) -> None:
    device_id = uuid4()
    payload = DeviceCreate(
        device_id=device_id,
        name="edge-router",
        device_type=DeviceType.ROUTER,
        ip_address="192.168.1.1",
        status=DeviceStatus.ONLINE,
    )

    added_device = repository.add_device(payload)
    assert added_device.device_id == device_id
    assert repository.get_device(device_id) == added_device
    assert repository.list_devices() == [added_device]
    assert repository.get_device(uuid4()) is None

    updated_device = repository.update_status(device_id, DeviceStatus.OFFLINE)
    assert updated_device is not None
    assert updated_device.status == DeviceStatus.OFFLINE
    assert repository.update_status(uuid4(), DeviceStatus.OFFLINE) is None

    alert = AlertResponse(
        device_id=device_id,
        message="Device went offline.",
        timestamp=datetime(2026, 11, 30, 12, 0, 0),
    )
    assert repository.save_alert(alert) == alert
    assert repository.list_alerts() == [alert]


def test_sqlalchemy_service_raises_duplicate_and_missing_device_errors(
    temporary_session_factory,
) -> None:
    device_id = uuid4()
    with temporary_session_factory() as session:
        service = DeviceService(SQLAlchemyDeviceRepository(session))
        payload = DeviceCreate(
            device_id=device_id,
            name="edge-router",
            device_type=DeviceType.ROUTER,
            ip_address="192.168.1.1",
            status=DeviceStatus.ONLINE,
        )
        service.register(payload)

        with pytest.raises(DeviceAlreadyExistsError):
            service.register(payload)
        with pytest.raises(DeviceNotFoundError):
            service.get_device(uuid4())
        with pytest.raises(DeviceNotFoundError):
            service.update_status(uuid4(), DeviceStatus.OFFLINE)


def test_sqlalchemy_service_summary_uses_persisted_devices(
    temporary_session_factory,
) -> None:
    with temporary_session_factory() as session:
        service = DeviceService(SQLAlchemyDeviceRepository(session))
        for device_type, status in (
            (DeviceType.SERVER, DeviceStatus.ONLINE),
            (DeviceType.ROUTER, DeviceStatus.ONLINE),
            (DeviceType.SERVER, DeviceStatus.OFFLINE),
        ):
            service.register(
                DeviceCreate(
                    device_id=uuid4(),
                    name="summary-device",
                    device_type=device_type,
                    ip_address="192.168.1.1",
                    status=status,
                )
            )

        summary = service.get_device_summary()

    assert summary.total_devices == 3
    assert summary.online_count == 2
    assert summary.offline_count == 1
    assert summary.device_types == ["router", "server"]


def test_online_to_offline_creates_one_alert_and_persists_across_sessions(
    temporary_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    device_id = uuid4()
    monkeypatch.setattr(database, "SessionLocal", temporary_session_factory)
    unit_of_work = database.get_session()
    request_session = next(unit_of_work)
    service = DeviceService(SQLAlchemyDeviceRepository(request_session))
    service.register(
        DeviceCreate(
            device_id=device_id,
            name="alert-router",
            device_type=DeviceType.ROUTER,
            ip_address="192.168.1.5",
            status=DeviceStatus.ONLINE,
        )
    )
    service.update_status(device_id, DeviceStatus.OFFLINE)
    service.update_status(device_id, DeviceStatus.OFFLINE)
    with pytest.raises(StopIteration):
        next(unit_of_work)

    with temporary_session_factory() as verification_session:
        repository = SQLAlchemyDeviceRepository(verification_session)
        device = repository.get_device(device_id)
        alerts = repository.list_alerts()

    assert device is not None
    assert device.status == DeviceStatus.OFFLINE
    assert len(alerts) == 1
    assert alerts[0].device_id == device_id


def test_status_and_alert_changes_roll_back_with_request_dependency(
    temporary_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(database, "SessionLocal", temporary_session_factory)

    device_id = uuid4()
    with temporary_session_factory() as setup_session:
        setup_session.add(
            DeviceRow(
                device_id=device_id,
                name="rollback-router",
                device_type="router",
                ip_address="192.168.1.2",
                status=DeviceStatus.ONLINE.value,
            )
        )
        setup_session.commit()

    unit_of_work = database.get_session()
    request_session = next(unit_of_work)
    service = DeviceService(SQLAlchemyDeviceRepository(request_session))
    updated = service.update_status(device_id, DeviceStatus.OFFLINE)

    assert updated.status == DeviceStatus.OFFLINE
    assert request_session.get(DeviceRow, device_id).status == DeviceStatus.OFFLINE
    staged_alerts = request_session.scalars(select(AlertRow)).all()
    assert len(staged_alerts) == 1

    with pytest.raises(RuntimeError, match="injected request failure"):
        unit_of_work.throw(RuntimeError("injected request failure"))

    with temporary_session_factory() as verification_session:
        persisted_device = verification_session.get(DeviceRow, device_id)
        persisted_alerts = verification_session.scalars(select(AlertRow)).all()

    assert persisted_device is not None
    assert persisted_device.status == DeviceStatus.ONLINE.value
    assert persisted_alerts == []