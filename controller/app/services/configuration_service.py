"""Business logic for desired configuration updates and gRPC synchronization."""

from dataclasses import dataclass
import logging
from typing import Any

from controller.app.core.exceptions import DeviceCommunicationError, DeviceNotFoundError
from controller.app.grpc.device_client import GrpcDeviceClient
from controller.app.models.controller import (
    CONFIG_FIELD_NAMES,
    DeviceConfigurationRecord,
    DeviceSyncStateRecord,
    SYNC_STATUS_IN_SYNC,
)
from controller.app.repositories.configuration_repository import ConfigurationRepository
from controller.app.repositories.device_repository import DeviceRepository


logger = logging.getLogger("controller.configuration_service")


@dataclass(frozen=True)
class DesiredConfigurationView:
    """View returned for GET /api/devices/{id}/config."""

    device_record_id: int
    device_id: str
    configuration: DeviceConfigurationRecord
    sync_state: DeviceSyncStateRecord


@dataclass(frozen=True)
class ConfigurationUpdateOutcome:
    """Result returned for PUT /api/devices/{id}/config."""

    device_record_id: int
    device_id: str
    configuration: DeviceConfigurationRecord
    sync_state: DeviceSyncStateRecord
    applied: bool
    applied_version: int | None
    message: str


class ConfigurationService:
    """Manages controller-side desired configuration and synchronization over gRPC."""

    def __init__(
        self,
        device_repository: DeviceRepository,
        configuration_repository: ConfigurationRepository,
        grpc_client: GrpcDeviceClient,
    ) -> None:
        self._device_repo = device_repository
        self._config_repo = configuration_repository
        self._grpc_client = grpc_client

    def get_desired_configuration(self, device_record_id: int) -> DesiredConfigurationView:
        """Retrieve the controller's desired configuration for a registered device."""
        detail = self._device_repo.get_device_detail(device_record_id)
        if detail is None:
            raise DeviceNotFoundError(f"Device with ID {device_record_id} was not found.")
        return DesiredConfigurationView(
            device_record_id=detail.device.id,
            device_id=detail.device.device_id,
            configuration=detail.configuration,
            sync_state=detail.sync_state,
        )

    def update_desired_configuration(
        self,
        device_record_id: int,
        updates: dict[str, Any],
    ) -> ConfigurationUpdateOutcome:
        """Merge desired fields, increment version (unless retrying failed version), and push via gRPC."""
        detail = self._device_repo.get_device_detail(device_record_id)
        if detail is None:
            raise DeviceNotFoundError(f"Device with ID {device_record_id} was not found.")

        existing_cfg = detail.configuration
        existing_sync = detail.sync_state

        merged = {
            field_name: (
                updates[field_name]
                if field_name in updates
                else getattr(existing_cfg, field_name)
            )
            for field_name in CONFIG_FIELD_NAMES
        }
        merged_tuple = tuple(merged[field_name] for field_name in CONFIG_FIELD_NAMES)

        is_retry_same_version = (
            existing_cfg.config_version > 0
            and existing_sync.sync_status != SYNC_STATUS_IN_SYNC
            and merged_tuple == existing_cfg.settings_tuple()
        )

        if is_retry_same_version:
            desired_cfg, sync_state = self._config_repo.mark_sync_attempt_pending(
                device_record_id
            )
        else:
            next_version = existing_cfg.config_version + 1
            desired_cfg, sync_state = self._config_repo.save_desired_configuration_pending(
                device_record_id=device_record_id,
                device_name=merged["device_name"],
                mac_address=merged["mac_address"],
                ssid=merged["ssid"],
                vlan_id=merged["vlan_id"],
                location=merged["location"],
                device_type=merged["device_type"],
                config_version=next_version,
            )

        try:
            apply_result = self._grpc_client.apply_configuration(
                detail.device.management_ip,
                desired_cfg,
            )
        except DeviceCommunicationError as exc:
            error_msg = str(exc)
            self._config_repo.mark_out_of_sync(
                device_record_id,
                error_message=error_msg,
            )
            logger.warning(
                "Configuration v%s delivery failed for device %s (%s): %s",
                desired_cfg.config_version,
                detail.device.device_id,
                detail.device.management_ip,
                error_msg,
            )
            raise DeviceCommunicationError(
                error_msg,
                sync_status="OUT_OF_SYNC",
                config_version=desired_cfg.config_version,
            ) from exc

        if apply_result.success and apply_result.applied_version == desired_cfg.config_version:
            updated_sync = self._config_repo.mark_in_sync(device_record_id)
            logger.info(
                "Device %s acknowledged configuration v%s (IN_SYNC).",
                detail.device.device_id,
                desired_cfg.config_version,
            )
            return ConfigurationUpdateOutcome(
                device_record_id=device_record_id,
                device_id=detail.device.device_id,
                configuration=desired_cfg,
                sync_state=updated_sync,
                applied=True,
                applied_version=apply_result.applied_version,
                message=apply_result.message or "Configuration applied and synchronized.",
            )

        rejection_reason = (
            f"Device did not acknowledge version {desired_cfg.config_version} "
            f"(applied_version={apply_result.applied_version}): {apply_result.message}"
        )
        updated_sync = self._config_repo.mark_out_of_sync(
            device_record_id,
            error_message=rejection_reason,
        )
        logger.warning(
            "Device %s rejected or mismatched configuration v%s: %s",
            detail.device.device_id,
            desired_cfg.config_version,
            rejection_reason,
        )
        return ConfigurationUpdateOutcome(
            device_record_id=device_record_id,
            device_id=detail.device.device_id,
            configuration=desired_cfg,
            sync_state=updated_sync,
            applied=False,
            applied_version=apply_result.applied_version,
            message=rejection_reason,
        )
