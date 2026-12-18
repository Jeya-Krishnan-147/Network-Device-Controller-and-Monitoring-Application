"""SQLite repository for desired device configuration and synchronization state."""

import logging
import sqlite3

from controller.app.core.database import ControllerDatabase
from controller.app.core.exceptions import DatabaseError
from controller.app.models.controller import (
    DeviceConfigurationRecord,
    DeviceSyncStateRecord,
    SYNC_STATUS_IN_SYNC,
    SYNC_STATUS_OUT_OF_SYNC,
    SYNC_STATUS_PENDING,
)
from controller.app.repositories.device_repository import DeviceRepository, utc_now_iso


logger = logging.getLogger("controller.configuration_repository")


class ConfigurationRepository:
    """Persists desired configurations and sync state transitions."""

    def __init__(self, db: ControllerDatabase) -> None:
        self._db = db

    def get_configuration_and_sync_state(
        self,
        device_record_id: int,
    ) -> tuple[DeviceConfigurationRecord, DeviceSyncStateRecord] | None:
        """Fetch desired configuration and sync state for a device record ID."""
        try:
            with self._db.read_connection() as conn:
                config_row = conn.execute(
                    """
                    SELECT
                        id,
                        device_record_id,
                        device_name,
                        mac_address,
                        ssid,
                        vlan_id,
                        location,
                        device_type,
                        config_version,
                        last_config_update,
                        updated_at
                    FROM device_configurations
                    WHERE device_record_id = ?;
                    """,
                    (device_record_id,),
                ).fetchone()
                if config_row is None:
                    return None

                sync_row = conn.execute(
                    """
                    SELECT
                        id,
                        device_record_id,
                        sync_status,
                        last_sync_attempt,
                        last_successful_sync,
                        last_error
                    FROM device_sync_state
                    WHERE device_record_id = ?;
                    """,
                    (device_record_id,),
                ).fetchone()
        except sqlite3.Error as exc:
            logger.error("Database error fetching configuration: %s", exc)
            raise DatabaseError("Failed to fetch desired configuration.") from exc

        if sync_row is None:
            raise DatabaseError("Device sync state record is missing.")

        return (
            DeviceRepository._row_to_config(config_row),
            DeviceRepository._row_to_sync_state(sync_row),
        )

    def save_desired_configuration_pending(
        self,
        *,
        device_record_id: int,
        device_name: str | None,
        mac_address: str | None,
        ssid: str | None,
        vlan_id: int | None,
        location: str | None,
        device_type: str | None,
        config_version: int,
        attempt_timestamp: str | None = None,
    ) -> tuple[DeviceConfigurationRecord, DeviceSyncStateRecord]:
        """Atomically save desired configuration and mark sync status PENDING."""
        now = attempt_timestamp or utc_now_iso()
        try:
            with self._db.transaction() as conn:
                cfg_cursor = conn.execute(
                    """
                    UPDATE device_configurations
                    SET
                        device_name = ?,
                        mac_address = ?,
                        ssid = ?,
                        vlan_id = ?,
                        location = ?,
                        device_type = ?,
                        config_version = ?,
                        last_config_update = ?,
                        updated_at = ?
                    WHERE device_record_id = ?;
                    """,
                    (
                        device_name,
                        mac_address,
                        ssid,
                        vlan_id,
                        location,
                        device_type,
                        config_version,
                        now,
                        now,
                        device_record_id,
                    ),
                )
                if cfg_cursor.rowcount != 1:
                    raise DatabaseError("Desired configuration record could not be updated.")

                sync_cursor = conn.execute(
                    """
                    UPDATE device_sync_state
                    SET
                        sync_status = ?,
                        last_sync_attempt = ?
                    WHERE device_record_id = ?;
                    """,
                    (SYNC_STATUS_PENDING, now, device_record_id),
                )
                if sync_cursor.rowcount != 1:
                    raise DatabaseError("Device sync state record could not be updated.")

                conn.execute(
                    "UPDATE devices SET updated_at = ? WHERE id = ?;",
                    (now, device_record_id),
                )
        except DatabaseError:
            raise
        except sqlite3.Error as exc:
            logger.error("Database error saving desired configuration: %s", exc)
            raise DatabaseError("Failed to save desired configuration.") from exc

        loaded = self.get_configuration_and_sync_state(device_record_id)
        if loaded is None:
            raise DatabaseError("Updated configuration record could not be reloaded.")
        return loaded

    def mark_sync_attempt_pending(
        self,
        device_record_id: int,
        *,
        attempt_timestamp: str | None = None,
    ) -> tuple[DeviceConfigurationRecord, DeviceSyncStateRecord]:
        """Mark sync status PENDING for a retry of the existing desired configuration version."""
        now = attempt_timestamp or utc_now_iso()
        try:
            with self._db.transaction() as conn:
                cursor = conn.execute(
                    """
                    UPDATE device_sync_state
                    SET
                        sync_status = ?,
                        last_sync_attempt = ?
                    WHERE device_record_id = ?;
                    """,
                    (SYNC_STATUS_PENDING, now, device_record_id),
                )
                if cursor.rowcount != 1:
                    raise DatabaseError("Device sync state record could not be updated.")
        except DatabaseError:
            raise
        except sqlite3.Error as exc:
            logger.error("Database error updating sync attempt: %s", exc)
            raise DatabaseError("Failed to record synchronization attempt.") from exc

        loaded = self.get_configuration_and_sync_state(device_record_id)
        if loaded is None:
            raise DatabaseError("Configuration record missing after sync attempt update.")
        return loaded

    def mark_in_sync(
        self,
        device_record_id: int,
        *,
        expected_version: int | None = None,
        sync_timestamp: str | None = None,
    ) -> DeviceSyncStateRecord:
        """Mark device synchronization IN_SYNC only if expected_version still matches latest desired version."""
        now = sync_timestamp or utc_now_iso()
        try:
            with self._db.transaction() as conn:
                if expected_version is not None:
                    cfg_row = conn.execute(
                        "SELECT config_version FROM device_configurations WHERE device_record_id = ?;",
                        (device_record_id,),
                    ).fetchone()
                    if cfg_row is None:
                        raise DatabaseError("Desired configuration record is missing.")
                    current_version = int(cfg_row["config_version"])
                    if current_version != expected_version:
                        conn.execute(
                            """
                            UPDATE device_sync_state
                            SET
                                sync_status = ?,
                                last_error = ?
                            WHERE device_record_id = ?;
                            """,
                            (
                                SYNC_STATUS_OUT_OF_SYNC,
                                (
                                    f"Ignored stale acknowledgment for version {expected_version}; "
                                    f"current desired version is {current_version}."
                                ),
                                device_record_id,
                            ),
                        )
                    else:
                        cursor = conn.execute(
                            """
                            UPDATE device_sync_state
                            SET
                                sync_status = ?,
                                last_successful_sync = ?,
                                last_error = NULL
                            WHERE device_record_id = ?;
                            """,
                            (SYNC_STATUS_IN_SYNC, now, device_record_id),
                        )
                        if cursor.rowcount != 1:
                            raise DatabaseError("Device sync state record could not be updated.")
                else:
                    cursor = conn.execute(
                        """
                        UPDATE device_sync_state
                        SET
                            sync_status = ?,
                            last_successful_sync = ?,
                            last_error = NULL
                        WHERE device_record_id = ?;
                        """,
                        (SYNC_STATUS_IN_SYNC, now, device_record_id),
                    )
                    if cursor.rowcount != 1:
                        raise DatabaseError("Device sync state record could not be updated.")
        except DatabaseError:
            raise
        except sqlite3.Error as exc:
            logger.error("Database error marking IN_SYNC: %s", exc)
            raise DatabaseError("Failed to update sync state to IN_SYNC.") from exc

        loaded = self.get_configuration_and_sync_state(device_record_id)
        if loaded is None:
            raise DatabaseError("Configuration record missing after IN_SYNC update.")
        return loaded[1]

    def mark_out_of_sync(
        self,
        device_record_id: int,
        *,
        error_message: str,
        expected_version: int | None = None,
    ) -> DeviceSyncStateRecord:
        """Mark device synchronization as OUT_OF_SYNC unless superseded by a newer version."""
        try:
            with self._db.transaction() as conn:
                if expected_version is not None:
                    cfg_row = conn.execute(
                        "SELECT config_version FROM device_configurations WHERE device_record_id = ?;",
                        (device_record_id,),
                    ).fetchone()
                    if cfg_row is None:
                        raise DatabaseError("Desired configuration record is missing.")
                    current_version = int(cfg_row["config_version"])
                    if current_version != expected_version:
                        logger.info(
                            "Skipped marking device_record_id=%s OUT_OF_SYNC for stale version %s; current desired version is %s.",
                            device_record_id,
                            expected_version,
                            current_version,
                        )
                        loaded = self.get_configuration_and_sync_state(device_record_id)
                        if loaded is None:
                            raise DatabaseError("Configuration record missing.")
                        return loaded[1]

                cursor = conn.execute(
                    """
                    UPDATE device_sync_state
                    SET
                        sync_status = ?,
                        last_error = ?
                    WHERE device_record_id = ?;
                    """,
                    (SYNC_STATUS_OUT_OF_SYNC, error_message, device_record_id),
                )
                if cursor.rowcount != 1:
                    raise DatabaseError("Device sync state record could not be updated.")
        except DatabaseError:
            raise
        except sqlite3.Error as exc:
            logger.error("Database error marking OUT_OF_SYNC: %s", exc)
            raise DatabaseError("Failed to update sync state to OUT_OF_SYNC.") from exc

        loaded = self.get_configuration_and_sync_state(device_record_id)
        if loaded is None:
            raise DatabaseError("Configuration record missing after OUT_OF_SYNC update.")
        return loaded[1]
