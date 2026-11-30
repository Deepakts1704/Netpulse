import asyncio
from uuid import uuid4

from app.services.probe import simulate_device_probe


def test_simulate_device_probe_returns_deterministic_result() -> None:
    device_id = str(uuid4())

    result = asyncio.run(simulate_device_probe(device_id))

    assert result == {
        "device_id": device_id,
        "reachable": True,
        "simulated": True,
    }