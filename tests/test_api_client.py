import json
import logging
import re
import sys
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
import structlog
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

import app.main as app_main
from app import logging_config
from app.db.database import Base, get_session
from app.db.models import AlertRow, DeviceRow
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository


@pytest.fixture
def test_client(tmp_path, monkeypatch, capfd):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    monkeypatch.setattr(app_main, "engine", engine)
    monkeypatch.setattr(logging_config, "_configured", False)
    app_logger = logging.getLogger("netpulse")
    monkeypatch.setattr(app_logger, "handlers", [])
    monkeypatch.setattr(app_logger, "level", app_logger.level)
    monkeypatch.setattr(app_logger, "propagate", app_logger.propagate)
    app = app_main.create_app()

    def override_get_session():
        session = session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app.dependency_overrides[get_session] = override_get_session
    try:
        with TestClient(app) as client:
            app_logger.handlers[0].setStream(sys.__stderr__)
            yield client, session_factory
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


@pytest.mark.parametrize("header", [None, "request_123-A", "invalid value", "a" * 65])
def test_request_id_headers_and_rendered_json(test_client, capfd, header):
    client, _ = test_client
    headers = {} if header is None else {"X-Request-ID": header}

    response = client.get("/health?token=DEMO-DO-NOT-USE", headers=headers)

    assert response.status_code == 200
    request_id = response.headers["X-Request-ID"]
    if header == "request_123-A":
        assert request_id == header
    else:
        assert re.fullmatch(r"[0-9a-f]{32}", request_id)
    lines = capfd.readouterr().err.splitlines()
    events = [json.loads(line) for line in lines]
    completions = [event for event in events if event["event"] == "request_completed"]
    assert len(completions) == 1
    event = completions[0]
    assert event["level"] == "info"
    assert event["request_id"] == request_id
    assert event["status_code"] == 200
    assert event["path"] == "/health"
    assert datetime.fromisoformat(event["timestamp"]).utcoffset() == timedelta(0)
    assert "DEMO-DO-NOT-USE" not in "\n".join(lines)


def test_rendered_json_redacts_fake_token(test_client, capfd):
    structlog.get_logger("netpulse.test").info(
        "redaction_demo", token="DEMO-DO-NOT-USE", device_id="RTRTEST"
    )

    lines = capfd.readouterr().err.splitlines()
    events = [json.loads(line) for line in lines]
    event = next(event for event in events if event["event"] == "redaction_demo")
    assert event["token"] == "***"
    assert event["device_id"] == "RTRTEST"
    assert "DEMO-DO-NOT-USE" not in "\n".join(lines)


def test_device_transition_persists_one_alert_and_preserves_errors(test_client):
    client, session_factory = test_client
    device_id = str(uuid4())
    missing_id = str(uuid4())
    payload = {
        "device_id": device_id,
        "name": "test-router",
        "device_type": "router",
        "ip_address": "192.0.2.1",
    }

    created = client.post("/devices", json=payload)
    duplicate = client.post("/devices", json=payload)
    missing = client.get(f"/devices/{missing_id}")
    invalid = client.post("/devices", json={"device_id": "invalid"})
    first_update = client.patch(f"/devices/{device_id}/status", json={"status": "offline"})
    second_update = client.patch(f"/devices/{device_id}/status", json={"status": "offline"})
    alerts = client.get("/alerts")

    assert created.status_code == 201
    assert set(created.json()) == {"device_id", "name", "device_type", "ip_address", "status"}
    assert duplicate.status_code == 409
    assert duplicate.json() == {"detail": f"Device {device_id} already exists"}
    assert missing.status_code == 404
    assert missing.json() == {"detail": f"Device {missing_id} not found"}
    assert invalid.status_code == 422
    assert first_update.status_code == second_update.status_code == 200
    assert first_update.json()["status"] == "offline"
    assert alerts.status_code == 200
    assert len(alerts.json()) == 1
    assert alerts.json()[0]["device_id"] == device_id
    assert set(alerts.json()[0]) == {"device_id", "message", "timestamp"}

    with session_factory() as session:
        device = session.scalar(select(DeviceRow).where(DeviceRow.device_id == UUID(device_id)))
        persisted_alerts = session.scalars(select(AlertRow)).all()
        assert device is not None
        assert device.status == "offline"
        assert len(persisted_alerts) == 1
        assert str(persisted_alerts[0].device_id) == device_id


def test_failed_alert_creation_rolls_back_status_and_alert(test_client, monkeypatch):
    client, session_factory = test_client
    device_id = uuid4()
    created = client.post(
        "/devices",
        json={
            "device_id": str(device_id),
            "name": "rollback-router",
            "device_type": "router",
            "ip_address": "192.0.2.2",
        },
    )
    assert created.status_code == 201
    save_alert = SQLAlchemyDeviceRepository.save_alert

    def fail_after_staging_alert(repository, alert):
        save_alert(repository, alert)
        raise RuntimeError("injected failure")

    monkeypatch.setattr(SQLAlchemyDeviceRepository, "save_alert", fail_after_staging_alert)
    with pytest.raises(RuntimeError, match="injected failure"):
        client.patch(f"/devices/{device_id}/status", json={"status": "offline"})

    with session_factory() as session:
        device = session.get(DeviceRow, device_id)
        assert device is not None
        assert device.status == "online"
        assert session.scalars(select(AlertRow)).all() == []


def test_device_list_filters_sorting_pagination_and_validation(test_client):
    client, session_factory = test_client
    rows = []
    for index in range(21):
        name = f"Device-{index + 1:02}"
        if index == 0:
            name = "Cisco-Router-01"
        elif index == 1:
            name = "Cisco-Server-02"
        rows.append(
            DeviceRow(
                device_id=UUID(int=index + 1),
                name=name,
                device_type=("router", "switch", "server")[index % 3],
                ip_address=f"192.0.2.{index + 1}",
                status="offline" if index % 2 else "online",
            )
        )
    with session_factory() as session:
        session.add_all(rows)
        session.commit()

    all_devices = client.get("/devices").json()
    offline = client.get("/devices", params={"status": "offline"}).json()
    routers = client.get("/devices", params={"device_type": "router"}).json()
    cisco = client.get("/devices", params={"search": "Cisco"}).json()
    combined = client.get(
        "/devices",
        params={"search": "Cisco", "status": "online", "device_type": "router"},
    ).json()
    no_matches = client.get("/devices", params={"search": "NoSuchDevice"}).json()
    page = client.get("/devices", params={"limit": 5, "offset": 5}).json()
    offset_only = client.get("/devices", params={"offset": 1}).json()

    assert len(all_devices) == 21
    assert [item["device_id"] for item in all_devices] == sorted(
        item["device_id"] for item in all_devices
    )
    assert all(item["status"] == "offline" for item in offline)
    assert all(item["device_type"] == "router" for item in routers)
    assert [item["name"] for item in cisco] == ["Cisco-Router-01", "Cisco-Server-02"]
    assert [item["name"] for item in combined] == ["Cisco-Router-01"]
    assert no_matches == []
    assert [item["device_id"] for item in page] == [
        item["device_id"] for item in all_devices[5:10]
    ]
    assert [item["device_id"] for item in offset_only] == [
        item["device_id"] for item in all_devices[1:21]
    ]
    assert client.get("/devices", params={"limit": 0}).status_code == 422
    assert client.get("/devices", params={"limit": 101}).status_code == 422
    assert client.get("/devices", params={"offset": -1}).status_code == 422