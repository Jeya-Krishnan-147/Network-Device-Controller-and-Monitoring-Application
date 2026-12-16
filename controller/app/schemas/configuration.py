"""Pydantic schemas for controller desired-configuration endpoints."""

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator, model_validator


_MAC_REGEX = re.compile(r"^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")
_UPDATABLE_FIELDS = (
    "device_name",
    "mac_address",
    "ssid",
    "vlan_id",
    "location",
    "device_type",
)


class DesiredConfigurationPayload(BaseModel):
    """Serializable representation of a device's controller-stored desired configuration."""

    device_name: str | None = None
    mac_address: str | None = None
    ssid: str | None = None
    vlan_id: int | None = None
    location: str | None = None
    device_type: str | None = None
    config_version: int = 0
    last_config_update: str | None = None


class DeviceAppliedConfigurationPayload(BaseModel):
    """Serializable representation of the live configuration applied on a device."""

    device_name: str | None = None
    mac_address: str | None = None
    ssid: str | None = None
    vlan_id: int | None = None
    location: str | None = None
    device_type: str | None = None
    config_version: int = 0


class DesiredConfigurationResponse(BaseModel):
    """Response returned by GET /api/devices/{id}/config."""

    device_record_id: int
    device_id: str
    controller_configuration: DesiredConfigurationPayload
    device_configuration: DeviceAppliedConfigurationPayload | None = None
    device_reachable: bool
    sync_status: str
    last_sync_attempt: str | None = None
    last_successful_sync: str | None = None
    last_error: str | None = None


class ConfigurationUpdateRequest(BaseModel):
    """Validated payload for PUT /api/devices/{id}/config."""

    model_config = ConfigDict(extra="forbid")

    device_name: str | None = None
    mac_address: str | None = None
    ssid: str | None = None
    vlan_id: int | None = None
    location: str | None = None
    device_type: str | None = None

    @field_validator("device_name", "ssid", "location", "device_type", mode="before")
    @classmethod
    def _validate_non_empty_string(cls, value: Any) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Field must be a non-empty, non-whitespace string when provided.")
        return value.strip()

    @field_validator("mac_address", mode="before")
    @classmethod
    def _validate_mac_address(cls, value: Any) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("mac_address must be a non-empty string when provided.")
        cleaned = value.strip()
        if not _MAC_REGEX.match(cleaned):
            raise ValueError(
                "mac_address must follow standard format (e.g., AA:BB:CC:DD:EE:FF)."
            )
        return cleaned

    @field_validator("vlan_id", mode="before")
    @classmethod
    def _validate_vlan_id(cls, value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("vlan_id must be an integer between 1 and 4094.")
        if value < 1 or value > 4094:
            raise ValueError("vlan_id must be between 1 and 4094.")
        return value

    @model_validator(mode="after")
    def _validate_at_least_one_field(self) -> "ConfigurationUpdateRequest":
        provided = [f for f in _UPDATABLE_FIELDS if f in self.model_fields_set]
        if not provided:
            raise ValueError("At least one configuration field must be supplied for an update.")
        for field_name in provided:
            if getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null when explicitly provided.")
        return self


class ConfigurationUpdateResponse(BaseModel):
    """Response returned by PUT /api/devices/{id}/config."""

    device_record_id: int
    device_id: str
    configuration: DesiredConfigurationPayload
    config_version: int
    sync_status: str
    applied: bool
    applied_version: int | None = None
    message: str
