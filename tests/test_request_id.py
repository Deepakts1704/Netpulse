import asyncio
import json
import logging
import re
from uuid import uuid4

import pytest
import structlog

from app.dependencies import get_device_service
from app.logging_config import configure_logging
from app.main import create_app
from app.repositories.device_repository import InMemoryDeviceRepository
from app.services.device_service import DeviceService


async def make_request(
    app,
    header_value: str | None = None,
    path: str = "/test-context",
    method: str = "GET",
    body: dict | None = None,
    query_string: str = "",
):
    headers = [(b"host", b"testserver")]
    if header_value is not None:
        headers.append((b"x-request-id", header_value.encode("latin-1")))
    request_body = json.dumps(body).encode() if body is not None else b""
    if body is not None:
        headers.append((b"content-type", b"application/json"))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": query_string.encode(),
        "root_path": "",
        "headers": headers,
        "client": ("testclient", 50000),
        "server": ("testserver", 80),
    }
    messages = []
    received = False

    async def receive():
        nonlocal received
        if not received:
            received = True
            return {"type": "http.request", "body": request_body, "more_body": False}
        await asyncio.Event().wait()

    async def send(message):
        messages.append(message)

    await app(scope, receive, send)
    start = next(message for message in messages if message["type"] == "http.response.start")
    body = b"".join(message.get("body", b"") for message in messages if message["type"] == "http.response.body")
    return start["status"], dict(start["headers"]), json.loads(body)


@pytest.fixture
def context_app():
    app = create_app()

    @app.get("/test-context")
    async def context():
        await asyncio.sleep(0)
        return structlog.contextvars.get_contextvars()

    @app.get("/test-error")
    async def error():
        raise RuntimeError("request failed")

    @app.get("/test-secret-error")
    async def secret_error():
        raise RuntimeError("sensitive-exception-value")

    return app


@pytest.mark.parametrize("header_value", [None, "", "bad value", "a" * 65, "invalid!id"])
def test_invalid_or_missing_request_id_is_replaced(context_app, header_value):
    async def check():
        structlog.contextvars.bind_contextvars(stale="secret")
        status, headers, body = await make_request(context_app, header_value)
        request_id = headers[b"x-request-id"].decode()
        assert status == 200
        assert re.fullmatch(r"[0-9a-f]{32}", request_id)
        assert body == {"request_id": request_id}
        assert structlog.contextvars.get_contextvars() == {}

    asyncio.run(check())


def test_safe_request_ids_are_preserved_and_isolated(context_app):
    async def check():
        results = await asyncio.gather(
            make_request(context_app, "request_A-123"),
            make_request(context_app, "request_B-456"),
        )
        for expected, (status, headers, body) in zip(
            ("request_A-123", "request_B-456"), results
        ):
            assert status == 200
            assert headers[b"x-request-id"].decode() == expected
            assert body == {"request_id": expected}
        assert structlog.contextvars.get_contextvars() == {}

    asyncio.run(check())


def test_context_is_cleared_when_request_raises(context_app):
    async def check():
        with pytest.raises(RuntimeError, match="request failed"):
            await make_request(context_app, "safe-id", "/test-error")
        assert structlog.contextvars.get_contextvars() == {}

    asyncio.run(check())


def test_missing_device_response_and_log_include_request_id(
    context_app, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
):
    context_app.dependency_overrides[get_device_service] = lambda: DeviceService(
        InMemoryDeviceRepository()
    )
    configure_logging()
    monkeypatch.setattr(logging.getLogger("netpulse"), "handlers", [caplog.handler])
    device_id = uuid4()

    async def check():
        status, headers, body = await make_request(
            context_app, "request_404", f"/devices/{device_id}"
        )
        assert status == 404
        assert body == {"detail": f"Device {device_id} not found"}
        assert headers[b"x-request-id"] == b"request_404"
        assert structlog.contextvars.get_contextvars() == {}

    with caplog.at_level(logging.WARNING, logger="netpulse.requests"):
        asyncio.run(check())

    assert len(caplog.records) == 1
    event = json.loads(caplog.records[0].getMessage())
    assert event["event"] == "device_domain_error"
    assert event["error_type"] == "DeviceNotFoundError"
    assert event["device_id"] == str(device_id)
    assert event["request_id"] == "request_404"


def test_workflow_events_use_middleware_request_id_without_duplicates(
    context_app, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
):
    repository = InMemoryDeviceRepository()
    context_app.dependency_overrides[get_device_service] = lambda: DeviceService(repository)
    configure_logging()
    monkeypatch.setattr(logging.getLogger("netpulse"), "handlers", [caplog.handler])
    device_id = str(uuid4())

    async def check():
        created = await make_request(
            context_app,
            "registration-1",
            "/devices",
            "POST",
            {"device_id": device_id, "name": "router", "device_type": "router", "ip_address": "192.0.2.1"},
        )
        updated = await make_request(
            context_app, "status-1", f"/devices/{device_id}/status", "PATCH", {"status": "offline"}
        )
        repeated = await make_request(
            context_app, "status-2", f"/devices/{device_id}/status", "PATCH", {"status": "offline"}
        )
        assert created[0] == 201
        assert updated[0] == repeated[0] == 200
        assert len(repository.list_alerts()) == 1

    with caplog.at_level(logging.INFO, logger="netpulse.devices"):
        asyncio.run(check())

    events = [
        event for record in caplog.records
        if (event := json.loads(record.getMessage()))["event"] != "request_completed"
    ]
    assert [event["event"] for event in events] == [
        "device_registration_requested",
        "device_registered",
        "device_status_changed",
        "offline_alert_created",
    ]
    assert [event["request_id"] for event in events] == [
        "registration-1", "registration-1", "status-1", "status-1"
    ]
    assert all(event["device_id"] == device_id for event in events)


def test_request_completion_and_domain_error_logs(
    context_app, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
):
    repository = InMemoryDeviceRepository()
    context_app.dependency_overrides[get_device_service] = lambda: DeviceService(repository)
    configure_logging()
    monkeypatch.setattr(logging.getLogger("netpulse"), "handlers", [caplog.handler])
    device_id = str(uuid4())
    missing_id = str(uuid4())
    payload = {
        "device_id": device_id,
        "name": "private-device-name",
        "device_type": "router",
        "ip_address": "192.0.2.1",
    }

    async def check():
        created = await make_request(context_app, "create-1", "/devices", "POST", payload)
        duplicate = await make_request(context_app, "duplicate-1", "/devices", "POST", payload)
        missing = await make_request(
            context_app, "missing-1", f"/devices/{missing_id}", query_string="token=secret-query"
        )
        assert created[0] == 201
        assert duplicate[0] == 409
        assert duplicate[2] == {"detail": f"Device {device_id} already exists"}
        assert missing[0] == 404
        assert missing[2] == {"detail": f"Device {missing_id} not found"}

    with caplog.at_level(logging.INFO, logger="netpulse"):
        asyncio.run(check())

    events = [json.loads(record.getMessage()) for record in caplog.records]
    completions = [event for event in events if event["event"] == "request_completed"]
    assert len(completions) == 3
    assert [event["status_code"] for event in completions] == [201, 409, 404]
    assert [event["request_id"] for event in completions] == ["create-1", "duplicate-1", "missing-1"]
    assert completions[2]["method"] == "GET"
    assert completions[2]["path"] == "/devices/{device_id}"
    assert all(event["duration_ms"] >= 0 for event in completions)
    warnings = [event for event in events if event["level"] == "warning"]
    assert len(warnings) == 2
    assert [(event["error_type"], event["device_id"]) for event in warnings] == [
        ("DeviceAlreadyExistsError", device_id),
        ("DeviceNotFoundError", missing_id),
    ]
    assert "secret-query" not in caplog.text
    assert "private-device-name" not in caplog.text


def test_unexpected_error_is_reraised_with_sanitized_trace_and_one_completion(
    context_app, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
):
    configure_logging()
    monkeypatch.setattr(logging.getLogger("netpulse"), "handlers", [caplog.handler])

    async def check():
        with pytest.raises(RuntimeError, match="sensitive-exception-value"):
            await make_request(
                context_app, "failure-1", "/test-secret-error", query_string="token=secret-query"
            )
        assert structlog.contextvars.get_contextvars() == {}

    with caplog.at_level(logging.INFO, logger="netpulse"):
        asyncio.run(check())

    events = [json.loads(record.getMessage()) for record in caplog.records]
    assert [event["event"] for event in events] == ["request_failed", "request_completed"]
    assert events[0]["level"] == "error"
    assert events[0]["error_type"] == "RuntimeError"
    assert "Traceback" in events[0]["exception"]
    assert "sensitive-exception-value" not in events[0]["exception"]
    assert events[1]["status_code"] == 500
    assert events[1]["method"] == "GET"
    assert events[1]["path"] == "/test-secret-error"
    assert events[1]["duration_ms"] >= 0
    assert all(event["request_id"] == "failure-1" for event in events)
    assert "secret-query" not in caplog.text


def test_unmatched_request_uses_path_without_query_string(
    context_app, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
):
    configure_logging()
    monkeypatch.setattr(logging.getLogger("netpulse"), "handlers", [caplog.handler])

    async def check():
        status, _, _ = await make_request(
            context_app, "unmatched-1", "/no-such-route", query_string="token=secret-query"
        )
        assert status == 404

    with caplog.at_level(logging.INFO, logger="netpulse"):
        asyncio.run(check())

    events = [json.loads(record.getMessage()) for record in caplog.records]
    assert len(events) == 1
    assert events[0]["event"] == "request_completed"
    assert events[0]["path"] == "/no-such-route"
    assert events[0]["status_code"] == 404
    assert events[0]["request_id"] == "unmatched-1"
    assert "secret-query" not in caplog.text