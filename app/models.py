from datetime import datetime
from enum import StrEnum
import ipaddress
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DeviceStatus(StrEnum):
    ONLINE = "online"
    OFFLINE = "offline"


class DeviceType(StrEnum):
    ROUTER = "router"
    SWITCH = "switch"
    SERVER = "server"


class _IPv4Model(BaseModel):
    @field_validator("ip_address", check_fields=False)
    @classmethod
    def validate_ipv4(cls, value: str) -> str:
        try:
            address = ipaddress.ip_address(value)
        except ValueError as error:
            raise ValueError("ip_address must be a valid IPv4 address") from error
        if not isinstance(address, ipaddress.IPv4Address):
            raise ValueError("ip_address must be a valid IPv4 address")
        return str(address)


class DeviceCreate(_IPv4Model):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "device_id": "b78d7984-47b6-49bd-871f-c83d9cb843b2",
                    "name": "edge-router",
                    "device_type": "router",
                    "ip_address": "192.168.1.1",
                    "status": "online",
                }
            ]
        }
    )

    device_id: UUID
    name: str = Field(min_length=1, max_length=100)
    device_type: DeviceType
    ip_address: str
    status: DeviceStatus = DeviceStatus.ONLINE


class DeviceResponse(_IPv4Model):
    device_id: UUID
    name: str = Field(min_length=1, max_length=100)
    device_type: DeviceType
    ip_address: str
    status: DeviceStatus = DeviceStatus.ONLINE


class DeviceSummary(BaseModel):
    total_devices: int
    online_count: int
    offline_count: int
    device_types: list[str]


class StatusUpdate(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{"status": "offline"}]})

    status: DeviceStatus


class AlertResponse(BaseModel):
    device_id: UUID
    message: str
    timestamp: datetime


class HealthResponse(BaseModel):
    status: str