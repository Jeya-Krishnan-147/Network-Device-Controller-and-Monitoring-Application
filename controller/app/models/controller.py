"""Internal domain models and constants for the WLAN device controller."""

from dataclasses import dataclass


CONFIG_FIELD_NAMES = (
    "device_name",
    "mac_address",
    "ssid",
    "vlan_id",
    "location",
    "device_type",
)

SYNC_STATUS_PENDING = "PENDING"
SYNC_STATUS_IN_SYNC = "IN_SYNC"
SYNC_STATUS_OUT_OF_SYNC = "OUT_OF_SYNC"

HEALTH_STATUS_UNKNOWN = "UNKNOWN"
HEALTH_STATUS_ONLINE = "ONLINE"
HEALTH_STATUS_OFFLINE = "OFFLINE"


@dataclass(frozen=True)
class DeviceRecord:
    """Persisted device identity record."""

    id: int
    device_id: str
    management_ip: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class DeviceConfigurationRecord:
    """Persisted desired configuration record stored by the controller."""

    id: int
    device_record_id: int
    device_name: str | None
    mac_address: str | None
    ssid: str | None
    vlan_id: int | None
    location: str | None
    device_type: str | None
    config_version: int
    last_config_update: str | None
    updated_at: str

    def settings_tuple(self) -> tuple[str | None, str | None, str | None, int | None, str | None, str | None]:
        """Return configurable fields as a tuple for equality checks."""
        return (
            self.device_name,
            self.mac_address,
            self.ssid,
            self.vlan_id,
            self.location,
            self.device_type,
        )


@dataclass(frozen=True)
class DeviceSyncStateRecord:
    """Persisted synchronization status for a registered device."""

    id: int
    device_record_id: int
    sync_status: str
    last_sync_attempt: str | None
    last_successful_sync: str | None
    last_error: str | None


@dataclass(frozen=True)
class DeviceStatusHistoryRecord:
    """Persisted health status transition history entry."""

    id: int
    device_record_id: int
    status: str
    changed_at: str
    reason: str | None
    previous_status: str | None = None


@dataclass(frozen=True)
class DeviceMonitoringTarget:
    """Projection of registered device state required by the health monitor."""

    id: int
    device_id: str
    management_ip: str
    health_status: str
    sync_status: str
    config_version: int


@dataclass(frozen=True)
class HealthTransitionRecord:
    """Outcome of recording a device health status transition."""

    device_record_id: int
    previous_status: str
    new_status: str
    changed_at: str
    changed: bool


@dataclass(frozen=True)
class DeviceListItemRecord:
    """Projected summary row for device list responses."""

    id: int
    device_id: str
    management_ip: str
    health_status: str
    sync_status: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class DeviceDetailRecord:
    """Complete controller-side device view including desired configuration and sync state."""

    device: DeviceRecord
    configuration: DeviceConfigurationRecord
    sync_state: DeviceSyncStateRecord
    health_status: str


@dataclass(frozen=True)
class ControllerSummaryRecord:
    """Aggregated counts across all registered devices."""

    total_devices: int
    online_devices: int
    offline_devices: int
    unknown_devices: int
    in_sync_devices: int
    out_of_sync_devices: int
    pending_devices: int
