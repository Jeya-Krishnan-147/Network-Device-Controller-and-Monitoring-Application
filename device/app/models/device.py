"""Internal domain models for the simulated network device."""

from dataclasses import dataclass


CONFIG_FIELD_NAMES = (
    "device_name",
    "mac_address",
    "ssid",
    "vlan_id",
    "location",
    "device_type",
)


@dataclass(frozen=True)
class DeviceIdentity:
    """Immutable identity persisted for a single simulated network device."""

    device_id: str
    management_ip: str
    created_at: str | None = None


@dataclass(frozen=True)
class AppliedConfiguration:
    """Configuration state persisted on the simulated device."""

    device_name: str | None = None
    mac_address: str | None = None
    ssid: str | None = None
    vlan_id: int | None = None
    location: str | None = None
    device_type: str | None = None
    config_version: int = 0
    last_config_update: str | None = None

    def settings_tuple(self) -> tuple[str | None, str | None, str | None, int | None, str | None, str | None]:
        """Return the configurable fields tuple for equality comparison."""
        return (
            self.device_name,
            self.mac_address,
            self.ssid,
            self.vlan_id,
            self.location,
            self.device_type,
        )


@dataclass(frozen=True)
class ApplyConfigResult:
    """Outcome of attempting to apply a desired configuration on the device."""

    success: bool
    applied_version: int
    message: str
