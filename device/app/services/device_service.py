"""Application service layer for the simulated network device."""

from datetime import datetime, timezone
import logging

from device.app.core.config import DeviceConfig
from device.app.core.exceptions import (
    DeviceIdentityMismatchError,
    InvalidConfigurationError,
)
from device.app.models.device import (
    AppliedConfiguration,
    ApplyConfigResult,
    DeviceIdentity,
)
from device.app.repositories.sqlite_repository import SQLiteDeviceRepository


logger = logging.getLogger("device.service")

MIN_VLAN_ID = 1
MAX_VLAN_ID = 4094
_STRING_FIELDS = (
    "device_name",
    "mac_address",
    "ssid",
    "location",
    "device_type",
)


def _utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class DeviceService:
    """Orchestrates identity checks, configuration validation, and persistence."""

    def __init__(self, config: DeviceConfig, repository: SQLiteDeviceRepository) -> None:
        self._config = config
        self._repository = repository

    def get_device_info(self) -> DeviceIdentity:
        """Return validated device identity from persistent storage."""
        identity = self._repository.get_identity()
        if (
            identity.device_id != self._config.device_id
            or identity.management_ip != self._config.management_ip
        ):
            raise DeviceIdentityMismatchError(
                "Persisted device identity does not match configured device identity."
            )
        return identity

    def get_configuration(self) -> AppliedConfiguration:
        """Return currently applied configuration from persistent storage."""
        return self._repository.get_applied_configuration()

    def apply_configuration(
        self,
        *,
        device_name: str | None = None,
        mac_address: str | None = None,
        ssid: str | None = None,
        vlan_id: int | None = None,
        location: str | None = None,
        device_type: str | None = None,
        config_version: int | None = None,
    ) -> ApplyConfigResult:
        """Validate and apply an incoming configuration version."""
        if config_version is None or isinstance(config_version, bool) or not isinstance(config_version, int):
            raise InvalidConfigurationError("config_version is required and must be an integer.")
        if config_version <= 0:
            raise InvalidConfigurationError(
                f"config_version must be a positive integer; got {config_version}."
            )

        raw_strings = {
            "device_name": device_name,
            "mac_address": mac_address,
            "ssid": ssid,
            "location": location,
            "device_type": device_type,
        }
        for field_name in _STRING_FIELDS:
            value = raw_strings[field_name]
            if value is not None and not value.strip():
                raise InvalidConfigurationError(
                    f"{field_name} must be non-empty when provided; omit field for NULL."
                )

        if vlan_id is not None:
            if isinstance(vlan_id, bool) or not isinstance(vlan_id, int):
                raise InvalidConfigurationError("vlan_id must be an integer when provided.")
            if vlan_id < MIN_VLAN_ID or vlan_id > MAX_VLAN_ID:
                raise InvalidConfigurationError(
                    f"vlan_id must be between {MIN_VLAN_ID} and {MAX_VLAN_ID}; got {vlan_id}."
                )

        candidate = AppliedConfiguration(
            device_name=device_name,
            mac_address=mac_address,
            ssid=ssid,
            vlan_id=vlan_id,
            location=location,
            device_type=device_type,
            config_version=config_version,
            last_config_update=_utc_now_iso(),
        )
        result = self._repository.apply_configuration(candidate)
        logger.info(
            "ApplyConfiguration version=%s success=%s applied_version=%s",
            config_version,
            result.success,
            result.applied_version,
        )
        return result

    def echo(self, request_id: str) -> tuple[str, str, bool, str]:
        """Generate lightweight Echo health-check response tuple."""
        if not request_id or not request_id.strip():
            raise InvalidConfigurationError("Echo request_id is required and cannot be empty.")
        return (request_id, self._config.device_id, True, _utc_now_iso())
