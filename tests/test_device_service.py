import io
import json
import logging
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
import structlog

from app import logging_config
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


def test_registration_logs_only_event_and_device_id(
    service_and_repository: tuple[DeviceService, InMemoryDeviceRepository],
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, _ = service_and_repository
    payload = make_device()
    logging_config.configure_logging()
    monkeypatch.setattr(logging.getLogger("netpulse"), "handlers", [caplog.handler])

    with caplog.at_level(logging.INFO, logger="netpulse.devices"):
        service.register(payload)

    assert len(caplog.records) == 1
    assert caplog.records[0].levelno == logging.INFO
    event = json.loads(caplog.records[0].getMessage())
    assert set(event) == {"event", "level", "timestamp", "device_id"}
    assert event["event"] == "device_registered"
    assert event["level"] == "info"
    assert event["device_id"] == str(payload.device_id)
    assert datetime.fromisoformat(event["timestamp"]).utcoffset() == timedelta(0)


@pytest.mark.parametrize("operation", ["get", "update"])
def test_missing_device_does_not_log_in_service(
    service_and_repository: tuple[DeviceService, InMemoryDeviceRepository],
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
) -> None:
    service, _ = service_and_repository
    device_id = uuid4()
    logging_config.configure_logging()
    monkeypatch.setattr(logging.getLogger("netpulse"), "handlers", [caplog.handler])

    with caplog.at_level(logging.WARNING, logger="netpulse.devices"):
        with pytest.raises(DeviceNotFoundError):
            if operation == "get":
                service.get_device(device_id)
            else:
                service.update_status(device_id, DeviceStatus.OFFLINE)

    assert caplog.records == []


def test_logging_configuration_is_idempotent_and_preserves_uvicorn_handlers(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    app_logger = logging.getLogger("netpulse")
    root_logger = logging.getLogger()
    uvicorn_logger = logging.getLogger("uvicorn")
    uvicorn_handlers = list(uvicorn_logger.handlers)
    root_output = io.StringIO()
    root_handler = logging.StreamHandler(root_output)
    monkeypatch.setattr(logging_config, "_configured", False)
    monkeypatch.setattr(app_logger, "handlers", [])
    monkeypatch.setattr(app_logger, "level", app_logger.level)
    monkeypatch.setattr(app_logger, "propagate", app_logger.propagate)
    monkeypatch.setattr(root_logger, "handlers", [root_handler])

    logging_config.configure_logging()
    logging_config.configure_logging()
    structlog.get_logger("netpulse.devices").info("device_registered", device_id=str(uuid4()))

    assert app_logger.level == logging.INFO
    assert len(app_logger.handlers) == 1
    assert not app_logger.propagate
    assert uvicorn_logger.handlers == uvicorn_handlers
    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["event"] == "device_registered"
    assert root_output.getvalue() == ""


@pytest.mark.parametrize("field", ["password", "token", "TOKEN", "Api_Key", "Authorization", "SECRET"])
def test_sensitive_log_fields_are_redacted(
    field: str, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    logging_config.configure_logging()
    monkeypatch.setattr(logging.getLogger("netpulse"), "handlers", [caplog.handler])

    with caplog.at_level(logging.INFO, logger="netpulse.devices"):
        structlog.get_logger("netpulse.devices").info(
            "redaction_demo",
            device_id="RTRTEST",
            token_hint="safe-value",
            **{field: "DEMO-DO-NOT-USE"},
        )

    assert len(caplog.records) == 1
    event = json.loads(caplog.records[0].getMessage())
    assert event[field] == "***"
    assert event["device_id"] == "RTRTEST"
    assert event["token_hint"] == "safe-value"
    assert "DEMO-DO-NOT-USE" not in caplog.records[0].getMessage()