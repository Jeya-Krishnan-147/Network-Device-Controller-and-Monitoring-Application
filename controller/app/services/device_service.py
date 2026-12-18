"""Business logic for controller device onboarding, lookup, metadata, and deletion."""

import logging

from controller.app.core.exceptions import (
    DeviceIdentityMismatchError,
    DeviceNotFoundError,
    DuplicateDeviceError,
)
from controller.app.grpc.device_client import GrpcDeviceClient
from controller.app.models.controller import (
    ControllerSummaryRecord,
    DeviceDetailRecord,
    DeviceListItemRecord,
    DeviceRecord,
    DeviceStatusHistoryRecord,
    SYNC_STATUS_IN_SYNC,
    SYNC_STATUS_OUT_OF_SYNC,
)
from controller.app.repositories.device_repository import DeviceRepository


logger = logging.getLogger("controller.device_service")


class DeviceService:
    """Orchestrates device onboarding via gRPC and controller-side CRUD operations."""

    def __init__(
        self,
        device_repository: DeviceRepository,
        grpc_client: GrpcDeviceClient,
    ) -> None:
        self._device_repo = device_repository
        self._grpc_client = grpc_client

    def register_device(self, management_ip: str) -> DeviceDetailRecord:
        """Onboard a device by management IP after verifying identity and initial config via gRPC."""
        if self._device_repo.get_by_management_ip(management_ip) is not None:
            raise DuplicateDeviceError(
                f"Device with management IP {management_ip} is already registered."
            )

        remote_info = self._grpc_client.get_device_info(management_ip)

        if not remote_info.device_id or not remote_info.device_id.strip():
            raise DeviceIdentityMismatchError(
                f"Device at {management_ip} returned an empty device_id."
            )

        if remote_info.management_ip != management_ip:
            raise DeviceIdentityMismatchError(
                f"Device at {management_ip} reported mismatched management IP "
                f"{remote_info.management_ip!r}."
            )

        if self._device_repo.get_by_device_id(remote_info.device_id) is not None:
            raise DuplicateDeviceError(
                f"Device with device_id {remote_info.device_id!r} is already registered."
            )

        # Retrieve and verify live device configuration via gRPC before storing
        # initial desired state. Do not invoke ApplyConfiguration during onboarding.
        remote_config = self._grpc_client.get_configuration(management_ip)
        applied_version = remote_config.applied_version
        verified = (
            applied_version is not None
            and isinstance(applied_version, int)
            and applied_version >= 0
            and remote_config.config_version == applied_version
        )
        initial_version = applied_version if verified else max(0, int(remote_config.config_version or 0))
        initial_sync_status = SYNC_STATUS_IN_SYNC if verified else SYNC_STATUS_OUT_OF_SYNC
        initial_error = (
            None
            if verified
            else (
                "Initial configuration verification failed: device reported inconsistent "
                f"applied_version={applied_version!r} config_version={remote_config.config_version!r}."
            )
        )

        logger.info(
            "Verified device %s (%s) initial applied_version=%s sync_status=%s during onboarding.",
            remote_info.device_id,
            management_ip,
            applied_version,
            initial_sync_status,
        )

        detail = self._device_repo.create_device_with_initial_state(
            device_id=remote_info.device_id,
            management_ip=management_ip,
            device_name=remote_config.device_name,
            mac_address=remote_config.mac_address,
            ssid=remote_config.ssid,
            vlan_id=remote_config.vlan_id,
            location=remote_config.location,
            device_type=remote_config.device_type,
            config_version=initial_version,
            initial_sync_status=initial_sync_status,
            last_error=initial_error,
        )
        logger.info(
            "Registered device id=%s management_ip=%s record_id=%s sync_status=%s",
            detail.device.device_id,
            detail.device.management_ip,
            detail.device.id,
            detail.sync_state.sync_status,
        )
        return detail

    def list_devices(self) -> list[DeviceListItemRecord]:
        """List all registered devices."""
        return self._device_repo.list_devices()

    def get_device(self, record_id: int) -> DeviceDetailRecord:
        """Fetch full details for a single registered device."""
        detail = self._device_repo.get_device_detail(record_id)
        if detail is None:
            raise DeviceNotFoundError(f"Device with ID {record_id} was not found.")
        return detail

    def update_device_metadata(self, record_id: int) -> DeviceDetailRecord:
        """Update allowed non-identity metadata for a registered device."""
        detail = self._device_repo.touch_device_updated_at(record_id)
        if detail is None:
            raise DeviceNotFoundError(f"Device with ID {record_id} was not found.")
        return detail

    def delete_device(self, record_id: int) -> str:
        """Delete a device and its controller-side state; return its device_id."""
        detail = self._device_repo.get_device_detail(record_id)
        if detail is None:
            raise DeviceNotFoundError(f"Device with ID {record_id} was not found.")
        deleted = self._device_repo.delete_device(record_id)
        if not deleted:
            raise DeviceNotFoundError(f"Device with ID {record_id} was not found.")
        logger.info("Deleted controller record for device %s (id=%s)", detail.device.device_id, record_id)
        return detail.device.device_id

    def get_summary(self) -> ControllerSummaryRecord:
        """Return aggregate counts for the controller dashboard summary."""
        return self._device_repo.get_summary()

    def get_device_history(
        self,
        record_id: int,
    ) -> tuple[DeviceRecord, list[DeviceStatusHistoryRecord]]:
        """Retrieve a registered device and its health status transition history (newest first)."""
        device = self._device_repo.get_by_id(record_id)
        if device is None:
            raise DeviceNotFoundError(f"Device with ID {record_id} was not found.")
        transitions = self._device_repo.get_status_transitions(record_id)
        return device, transitions
