"""Business logic for desired configuration updates and gRPC synchronization."""

from dataclasses import dataclass
import logging
import threading
from typing import Any

from controller.app.core.exceptions import DeviceCommunicationError, DeviceNotFoundError
from controller.app.grpc.device_client import GrpcDeviceClient, RemoteDeviceConfiguration
from controller.app.models.controller import (
    CONFIG_FIELD_NAMES,
    DeviceConfigurationRecord,
    DeviceDetailRecord,
    DeviceSyncStateRecord,
    HEALTH_STATUS_OFFLINE,
    SYNC_STATUS_IN_SYNC,
    SYNC_STATUS_OUT_OF_SYNC,
    SYNC_STATUS_PENDING,
)
from controller.app.repositories.configuration_repository import ConfigurationRepository
from controller.app.repositories.device_repository import DeviceRepository


logger = logging.getLogger("controller.configuration_service")


def _remote_matches_desired(
    remote: RemoteDeviceConfiguration,
    desired: DeviceConfigurationRecord,
) -> bool:
    """Verify both applied configuration version and field values match desired config."""
    remote_version = (
        remote.applied_version if remote.applied_version is not None else remote.config_version
    )
    if remote.applied_version is None or remote_version != desired.config_version:
        return False
    remote_tuple = (
        remote.device_name,
        remote.mac_address,
        remote.ssid,
        remote.vlan_id,
        remote.location,
        remote.device_type,
    )
    return remote_tuple == desired.settings_tuple()


@dataclass(frozen=True)
class DesiredConfigurationView:
    """View returned for GET /api/devices/{id}/config."""

    device_record_id: int
    device_id: str
    controller_configuration: DeviceConfigurationRecord
    device_configuration: RemoteDeviceConfiguration | None
    device_reachable: bool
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
        self._locks_guard = threading.Lock()
        self._state_locks: dict[int, threading.Lock] = {}
        self._sync_locks: dict[int, threading.Lock] = {}

    def _get_state_lock(self, device_record_id: int) -> threading.Lock:
        with self._locks_guard:
            lock = self._state_locks.get(device_record_id)
            if lock is None:
                lock = threading.Lock()
                self._state_locks[device_record_id] = lock
            return lock

    def _get_sync_lock(self, device_record_id: int) -> threading.Lock:
        with self._locks_guard:
            lock = self._sync_locks.get(device_record_id)
            if lock is None:
                lock = threading.Lock()
                self._sync_locks[device_record_id] = lock
            return lock

    def get_desired_configuration(self, device_record_id: int) -> DesiredConfigurationView:
        """Retrieve controller desired configuration and live device applied configuration."""
        detail = self._device_repo.get_device_detail(device_record_id)
        if detail is None:
            raise DeviceNotFoundError(f"Device with ID {device_record_id} was not found.")

        device_configuration: RemoteDeviceConfiguration | None = None
        device_reachable = False
        try:
            device_configuration = self._grpc_client.get_configuration(
                detail.device.management_ip
            )
            device_reachable = True
        except DeviceCommunicationError as exc:
            logger.warning(
                "Unable to retrieve live configuration from device %s (%s): %s",
                detail.device.device_id,
                detail.device.management_ip,
                exc,
            )
        except Exception:
            logger.exception(
                "Unexpected error retrieving live configuration from device %s (%s).",
                detail.device.device_id,
                detail.device.management_ip,
            )

        return DesiredConfigurationView(
            device_record_id=detail.device.id,
            device_id=detail.device.device_id,
            controller_configuration=detail.configuration,
            device_configuration=device_configuration,
            device_reachable=device_reachable,
            sync_state=detail.sync_state,
        )

    def update_desired_configuration(
        self,
        device_record_id: int,
        updates: dict[str, Any],
    ) -> ConfigurationUpdateOutcome:
        """Merge desired fields, mark PENDING, and push latest configuration via gRPC."""
        with self._get_state_lock(device_record_id):
            detail = self._device_repo.get_device_detail(device_record_id)
            if detail is None:
                raise DeviceNotFoundError(f"Device with ID {device_record_id} was not found.")

            existing_cfg = detail.configuration
            merged = {
                field_name: (
                    updates[field_name]
                    if field_name in updates
                    else getattr(existing_cfg, field_name)
                )
                for field_name in CONFIG_FIELD_NAMES
            }
            merged_tuple = tuple(merged[field_name] for field_name in CONFIG_FIELD_NAMES)

            same_values_existing_version = (
                existing_cfg.config_version > 0
                and merged_tuple == existing_cfg.settings_tuple()
            )

            if same_values_existing_version:
                desired_cfg, _ = self._config_repo.mark_sync_attempt_pending(
                    device_record_id
                )
            else:
                next_version = existing_cfg.config_version + 1
                desired_cfg, _ = self._config_repo.save_desired_configuration_pending(
                    device_record_id=device_record_id,
                    device_name=merged["device_name"],
                    mac_address=merged["mac_address"],
                    ssid=merged["ssid"],
                    vlan_id=merged["vlan_id"],
                    location=merged["location"],
                    device_type=merged["device_type"],
                    config_version=next_version,
                )

            if detail.health_status == HEALTH_STATUS_OFFLINE:
                queued_sync = self._config_repo.mark_out_of_sync(
                    device_record_id,
                    expected_version=desired_cfg.config_version,
                    error_message=(
                        "Device is offline; desired configuration retained and queued "
                        "for automatic synchronization."
                    ),
                )
                logger.info(
                    "Device %s is OFFLINE; retained desired configuration v%s as OUT_OF_SYNC without blocking.",
                    detail.device.device_id,
                    desired_cfg.config_version,
                )
                return ConfigurationUpdateOutcome(
                    device_record_id=device_record_id,
                    device_id=detail.device.device_id,
                    configuration=desired_cfg,
                    sync_state=queued_sync,
                    applied=False,
                    applied_version=None,
                    message=(
                        f"Device is offline. Desired configuration version {desired_cfg.config_version} "
                        "saved and queued for synchronization."
                    ),
                )

        with self._get_sync_lock(device_record_id):
            with self._get_state_lock(device_record_id):
                latest = self._device_repo.get_device_detail(device_record_id)
                if latest is None:
                    raise DeviceNotFoundError(
                        f"Device with ID {device_record_id} was not found."
                    )
                if latest.configuration.config_version > desired_cfg.config_version:
                    logger.info(
                        "Skipping push of superseded v%s for device %s; newer v%s exists.",
                        desired_cfg.config_version,
                        latest.device.device_id,
                        latest.configuration.config_version,
                    )
                    return ConfigurationUpdateOutcome(
                        device_record_id=device_record_id,
                        device_id=latest.device.device_id,
                        configuration=latest.configuration,
                        sync_state=latest.sync_state,
                        applied=latest.sync_state.sync_status == SYNC_STATUS_IN_SYNC,
                        applied_version=(
                            latest.configuration.config_version
                            if latest.sync_state.sync_status == SYNC_STATUS_IN_SYNC
                            else None
                        ),
                        message=(
                            f"Superseded by newer desired configuration version "
                            f"{latest.configuration.config_version}."
                        ),
                    )
                if latest.health_status == HEALTH_STATUS_OFFLINE:
                    queued_sync = self._config_repo.mark_out_of_sync(
                        device_record_id,
                        expected_version=latest.configuration.config_version,
                        error_message=(
                            "Device is offline; desired configuration retained and queued "
                            "for automatic synchronization."
                        ),
                    )
                    return ConfigurationUpdateOutcome(
                        device_record_id=device_record_id,
                        device_id=latest.device.device_id,
                        configuration=latest.configuration,
                        sync_state=queued_sync,
                        applied=False,
                        applied_version=None,
                        message=(
                            f"Device is offline. Desired configuration version "
                            f"{latest.configuration.config_version} saved and queued for synchronization."
                        ),
                    )

            return self._push_desired_configuration(
                latest,
                latest.configuration,
                raise_on_comm_error=True,
            )

    def resynchronize_device(self, device_record_id: int) -> ConfigurationUpdateOutcome | None:
        """Verify parity or push retained desired configuration for a reachable device."""
        sync_lock = self._get_sync_lock(device_record_id)
        if not sync_lock.acquire(blocking=False):
            logger.debug(
                "Skipping automatic re-synchronization for device_record_id=%s; sync already in progress.",
                device_record_id,
            )
            return None

        try:
            with self._get_state_lock(device_record_id):
                detail = self._device_repo.get_device_detail(device_record_id)
                if detail is None:
                    return None

            sync_status = detail.sync_state.sync_status
            desired_cfg = detail.configuration
            desired_version = desired_cfg.config_version

            # Check live device configuration when GetConfiguration is available to detect
            # drift on IN_SYNC devices or avoid redundant pushes when already matching.
            remote_cfg: RemoteDeviceConfiguration | None = None
            try:
                candidate_cfg = self._grpc_client.get_configuration(detail.device.management_ip)
                if isinstance(candidate_cfg, RemoteDeviceConfiguration):
                    remote_cfg = candidate_cfg
            except DeviceCommunicationError as exc:
                if sync_status == SYNC_STATUS_IN_SYNC:
                    return None
                error_msg = str(exc)
                with self._get_state_lock(device_record_id):
                    latest = self._device_repo.get_device_detail(device_record_id)
                    if latest is None:
                        return None
                    updated_sync = self._config_repo.mark_out_of_sync(
                        device_record_id,
                        expected_version=latest.configuration.config_version,
                        error_message=error_msg,
                    )
                    return ConfigurationUpdateOutcome(
                        device_record_id=device_record_id,
                        device_id=latest.device.device_id,
                        configuration=latest.configuration,
                        sync_state=updated_sync,
                        applied=False,
                        applied_version=None,
                        message=error_msg,
                    )

            if sync_status == SYNC_STATUS_IN_SYNC:
                if remote_cfg is None or _remote_matches_desired(remote_cfg, desired_cfg):
                    return None

                mismatch_msg = (
                    f"Device applied configuration (version={remote_cfg.applied_version}) "
                    f"differs from controller desired version {desired_version}."
                )
                logger.warning(
                    "Detected configuration drift on %s: %s",
                    detail.device.device_id,
                    mismatch_msg,
                )
                with self._get_state_lock(device_record_id):
                    self._config_repo.mark_out_of_sync(
                        device_record_id,
                        expected_version=desired_version,
                        error_message=mismatch_msg,
                    )
                if desired_version <= 0:
                    reloaded = self._device_repo.get_device_detail(device_record_id)
                    if reloaded is None:
                        return None
                    return ConfigurationUpdateOutcome(
                        device_record_id=device_record_id,
                        device_id=reloaded.device.device_id,
                        configuration=reloaded.configuration,
                        sync_state=reloaded.sync_state,
                        applied=False,
                        applied_version=remote_cfg.applied_version,
                        message=mismatch_msg,
                    )

            if desired_version <= 0:
                if remote_cfg is None:
                    return None
                with self._get_state_lock(device_record_id):
                    if _remote_matches_desired(remote_cfg, desired_cfg):
                        updated_sync = self._config_repo.mark_in_sync(
                            device_record_id,
                            expected_version=0,
                        )
                        return ConfigurationUpdateOutcome(
                            device_record_id=device_record_id,
                            device_id=detail.device.device_id,
                            configuration=desired_cfg,
                            sync_state=updated_sync,
                            applied=True,
                            applied_version=0,
                            message="Device initial configuration verified as IN_SYNC.",
                        )
                    mismatch_msg = (
                        f"Device applied configuration (version={remote_cfg.applied_version}) "
                        "does not match controller initial version 0."
                    )
                    updated_sync = self._config_repo.mark_out_of_sync(
                        device_record_id,
                        expected_version=0,
                        error_message=mismatch_msg,
                    )
                    return ConfigurationUpdateOutcome(
                        device_record_id=device_record_id,
                        device_id=detail.device.device_id,
                        configuration=desired_cfg,
                        sync_state=updated_sync,
                        applied=False,
                        applied_version=remote_cfg.applied_version,
                        message=mismatch_msg,
                    )

            if remote_cfg is not None and _remote_matches_desired(remote_cfg, desired_cfg):
                with self._get_state_lock(device_record_id):
                    updated_sync = self._config_repo.mark_in_sync(
                        device_record_id,
                        expected_version=desired_version,
                    )
                    return ConfigurationUpdateOutcome(
                        device_record_id=device_record_id,
                        device_id=detail.device.device_id,
                        configuration=desired_cfg,
                        sync_state=updated_sync,
                        applied=True,
                        applied_version=remote_cfg.applied_version,
                        message=f"Device already has configuration version {desired_version} applied.",
                    )

            logger.info(
                "Automatic re-synchronization started for device %s (%s) version=%s sync_status=%s",
                detail.device.device_id,
                detail.device.management_ip,
                desired_version,
                sync_status,
            )
            with self._get_state_lock(device_record_id):
                latest_detail = self._device_repo.get_device_detail(device_record_id)
                if latest_detail is None:
                    return None
                desired_cfg, _ = self._config_repo.mark_sync_attempt_pending(device_record_id)
            return self._push_desired_configuration(
                latest_detail,
                desired_cfg,
                raise_on_comm_error=False,
            )
        finally:
            sync_lock.release()

    def _push_desired_configuration(
        self,
        detail: DeviceDetailRecord,
        desired_cfg: DeviceConfigurationRecord,
        *,
        raise_on_comm_error: bool,
    ) -> ConfigurationUpdateOutcome:
        """Send desired_cfg over gRPC ApplyConfiguration and persist sync outcome safely."""
        device_record_id = detail.device.id
        try:
            apply_result = self._grpc_client.apply_configuration(
                detail.device.management_ip,
                desired_cfg,
            )
        except DeviceCommunicationError as exc:
            error_msg = str(exc)
            logger.warning(
                "Configuration v%s delivery failed for device %s (%s): %s",
                desired_cfg.config_version,
                detail.device.device_id,
                detail.device.management_ip,
                error_msg,
            )
            with self._get_state_lock(device_record_id):
                latest = self._device_repo.get_device_detail(device_record_id)
                if latest is None:
                    raise DeviceNotFoundError(
                        f"Device with ID {device_record_id} was not found."
                    ) from exc
                if latest.configuration.config_version != desired_cfg.config_version:
                    logger.info(
                        "Ignoring failed delivery for superseded v%s on device %s; latest is v%s.",
                        desired_cfg.config_version,
                        latest.device.device_id,
                        latest.configuration.config_version,
                    )
                    return ConfigurationUpdateOutcome(
                        device_record_id=device_record_id,
                        device_id=latest.device.device_id,
                        configuration=latest.configuration,
                        sync_state=latest.sync_state,
                        applied=False,
                        applied_version=None,
                        message=(
                            f"Superseded by newer desired configuration version "
                            f"{latest.configuration.config_version}."
                        ),
                    )
                updated_sync = self._config_repo.mark_out_of_sync(
                    device_record_id,
                    expected_version=desired_cfg.config_version,
                    error_message=error_msg,
                )
            if raise_on_comm_error:
                raise DeviceCommunicationError(
                    error_msg,
                    sync_status=SYNC_STATUS_OUT_OF_SYNC,
                    config_version=desired_cfg.config_version,
                ) from exc
            return ConfigurationUpdateOutcome(
                device_record_id=device_record_id,
                device_id=detail.device.device_id,
                configuration=desired_cfg,
                sync_state=updated_sync,
                applied=False,
                applied_version=None,
                message=error_msg,
            )

        with self._get_state_lock(device_record_id):
            latest = self._device_repo.get_device_detail(device_record_id)
            if latest is None:
                raise DeviceNotFoundError(f"Device with ID {device_record_id} was not found.")
            if latest.configuration.config_version != desired_cfg.config_version:
                logger.warning(
                    "Ignored acknowledgment for superseded version %s on %s; latest desired version is %s.",
                    desired_cfg.config_version,
                    latest.device.device_id,
                    latest.configuration.config_version,
                )
                return ConfigurationUpdateOutcome(
                    device_record_id=device_record_id,
                    device_id=latest.device.device_id,
                    configuration=latest.configuration,
                    sync_state=latest.sync_state,
                    applied=False,
                    applied_version=apply_result.applied_version,
                    message=(
                        f"Ignored acknowledgment for superseded version {desired_cfg.config_version}; "
                        f"current desired version is {latest.configuration.config_version}."
                    ),
                )

            if (
                apply_result.success
                and apply_result.applied_version is not None
                and apply_result.applied_version == desired_cfg.config_version
            ):
                updated_sync = self._config_repo.mark_in_sync(
                    device_record_id,
                    expected_version=desired_cfg.config_version,
                )
                if updated_sync.sync_status == SYNC_STATUS_IN_SYNC:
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

                stale_msg = updated_sync.last_error or (
                    f"Ignored stale acknowledgment for version {desired_cfg.config_version}."
                )
                return ConfigurationUpdateOutcome(
                    device_record_id=device_record_id,
                    device_id=detail.device.device_id,
                    configuration=desired_cfg,
                    sync_state=updated_sync,
                    applied=False,
                    applied_version=apply_result.applied_version,
                    message=stale_msg,
                )

            rejection_reason = (
                f"Device did not acknowledge version {desired_cfg.config_version} "
                f"(applied_version={apply_result.applied_version}): {apply_result.message}"
            )
            updated_sync = self._config_repo.mark_out_of_sync(
                device_record_id,
                expected_version=desired_cfg.config_version,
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
