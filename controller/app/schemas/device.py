"""Pydantic schemas for device registration, queries, metadata updates, and summary."""

import ipaddress
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator

from controller.app.schemas.configuration import DesiredConfigurationPayload


class DeviceCreateRequest(BaseModel):
    """Request payload for POST /api/devices."""

    model_config = ConfigDict(extra="forbid")

    management_ip: str

    @field_validator("management_ip", mode="before")
    @classmethod
    def _validate_ipv4(cls, value: Any) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("management_ip must be a valid IPv4 address string.")
        try:
            parsed = ipaddress.IPv4Address(value.strip())
        except ipaddress.AddressValueError as exc:
            raise ValueError(f"Invalid IPv4 address: {value!r}.") from exc
        return str(parsed)


class DeviceMetadataUpdateRequest(BaseModel):
    """Request payload for PUT /api/devices/{id}. Identity and management_ip are immutable."""

    model_config = ConfigDict(extra="forbid")


class DeviceSyncStateResponse(BaseModel):
    """Synchronization state projection for device responses."""

    sync_status: str
    last_sync_attempt: str | None = None
    last_successful_sync: str | None = None
    last_error: str | None = None


class DeviceListItemResponse(BaseModel):
    """Summary entry returned in GET /api/devices."""

    id: int
    device_id: str
    management_ip: str
    health_status: str
    sync_status: str
    created_at: str
    updated_at: str


class DeviceDetailResponse(BaseModel):
    """Complete device detail returned by POST /api/devices, GET /api/devices/{id}, and PUT."""

    id: int
    device_id: str
    management_ip: str
    health_status: str
    sync_state: DeviceSyncStateResponse
    desired_configuration: DesiredConfigurationPayload
    created_at: str
    updated_at: str


class DeviceDeleteResponse(BaseModel):
    """Confirmation payload returned by DELETE /api/devices/{id}."""

    deleted: bool
    id: int
    device_id: str


class DeviceSummaryResponse(BaseModel):
    """Aggregate device health and synchronization counters for GET /api/summary."""

    total_devices: int
    online_devices: int
    offline_devices: int
    unknown_devices: int
    in_sync_devices: int
    out_of_sync_devices: int
    pending_devices: int


class DeviceStatusHistoryItemResponse(BaseModel):
    """Single health status transition event for a registered device."""

    previous_status: str
    new_status: str
    timestamp: str
    reason: str | None = None


class DeviceHistoryResponse(BaseModel):
    """Status transition history returned by GET /api/devices/{id}/history."""

    device_record_id: int
    device_id: str
    history: list[DeviceStatusHistoryItemResponse]
