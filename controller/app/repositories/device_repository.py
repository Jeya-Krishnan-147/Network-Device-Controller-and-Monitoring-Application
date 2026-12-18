"""SQLite repository for controller-managed devices, sync state, and status history."""

from datetime import datetime, timezone
import logging
import sqlite3

from controller.app.core.database import ControllerDatabase
from controller.app.core.exceptions import DatabaseError, DuplicateDeviceError
from controller.app.models.controller import (
    ControllerSummaryRecord,
    DeviceConfigurationRecord,
    DeviceDetailRecord,
    DeviceListItemRecord,
    DeviceMonitoringTarget,
    DeviceRecord,
    DeviceStatusHistoryRecord,
    DeviceSyncStateRecord,
    HEALTH_STATUS_OFFLINE,
    HEALTH_STATUS_ONLINE,
    HEALTH_STATUS_UNKNOWN,
    HealthTransitionRecord,
    SYNC_STATUS_IN_SYNC,
    SYNC_STATUS_OUT_OF_SYNC,
    SYNC_STATUS_PENDING,
)


logger = logging.getLogger("controller.device_repository")


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class DeviceRepository:
    """Data access layer for device registration, queries, metadata updates, and deletion."""

    def __init__(self, db: ControllerDatabase) -> None:
        self._db = db

    def get_by_id(self, record_id: int) -> DeviceRecord | None:
        """Fetch a device record by primary key ID."""
        try:
            with self._db.read_connection() as conn:
                row = conn.execute(
                    """
                    SELECT id, device_id, management_ip, created_at, updated_at
                    FROM devices
                    WHERE id = ?;
                    """,
                    (record_id,),
                ).fetchone()
        except sqlite3.Error as exc:
            logger.error("Database error in get_by_id: %s", exc)
            raise DatabaseError("Failed to query device.") from exc

        return self._row_to_device(row) if row is not None else None

    def get_by_management_ip(self, management_ip: str) -> DeviceRecord | None:
        """Fetch a device record by static management IP."""
        try:
            with self._db.read_connection() as conn:
                row = conn.execute(
                    """
                    SELECT id, device_id, management_ip, created_at, updated_at
                    FROM devices
                    WHERE management_ip = ?;
                    """,
                    (management_ip,),
                ).fetchone()
        except sqlite3.Error as exc:
            logger.error("Database error in get_by_management_ip: %s", exc)
            raise DatabaseError("Failed to query device by management IP.") from exc

        return self._row_to_device(row) if row is not None else None

    def get_by_device_id(self, device_id: str) -> DeviceRecord | None:
        """Fetch a device record by unique device_id."""
        try:
            with self._db.read_connection() as conn:
                row = conn.execute(
                    """
                    SELECT id, device_id, management_ip, created_at, updated_at
                    FROM devices
                    WHERE device_id = ?;
                    """,
                    (device_id,),
                ).fetchone()
        except sqlite3.Error as exc:
            logger.error("Database error in get_by_device_id: %s", exc)
            raise DatabaseError("Failed to query device by device_id.") from exc

        return self._row_to_device(row) if row is not None else None

    def create_device_with_initial_state(
        self,
        *,
        device_id: str,
        management_ip: str,
        device_name: str | None = None,
        mac_address: str | None = None,
        ssid: str | None = None,
        vlan_id: int | None = None,
        location: str | None = None,
        device_type: str | None = None,
        config_version: int = 0,
        initial_sync_status: str = SYNC_STATUS_PENDING,
        last_error: str | None = None,
    ) -> DeviceDetailRecord:
        """Atomically insert device identity, initial config, sync state, and UNKNOWN health status."""
        now = utc_now_iso()
        last_config_update = now if config_version > 0 else None
        last_sync_attempt = now if initial_sync_status == SYNC_STATUS_IN_SYNC else None
        last_successful_sync = now if initial_sync_status == SYNC_STATUS_IN_SYNC else None
        try:
            with self._db.transaction() as conn:
                cursor = conn.execute(
                    """
                    INSERT INTO devices (device_id, management_ip, created_at, updated_at)
                    VALUES (?, ?, ?, ?);
                    """,
                    (device_id, management_ip, now, now),
                )
                record_id = int(cursor.lastrowid)

                conn.execute(
                    """
                    INSERT INTO device_configurations (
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
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        record_id,
                        device_name,
                        mac_address,
                        ssid,
                        vlan_id,
                        location,
                        device_type,
                        config_version,
                        last_config_update,
                        now,
                    ),
                )

                conn.execute(
                    """
                    INSERT INTO device_sync_state (
                        device_record_id,
                        sync_status,
                        last_sync_attempt,
                        last_successful_sync,
                        last_error
                    )
                    VALUES (?, ?, ?, ?, ?);
                    """,
                    (
                        record_id,
                        initial_sync_status,
                        last_sync_attempt,
                        last_successful_sync,
                        last_error,
                    ),
                )

                conn.execute(
                    """
                    INSERT INTO device_status_history (
                        device_record_id,
                        previous_status,
                        status,
                        changed_at,
                        reason
                    )
                    VALUES (?, NULL, ?, ?, ?);
                    """,
                    (record_id, HEALTH_STATUS_UNKNOWN, now, "Initial device registration"),
                )
        except sqlite3.IntegrityError as exc:
            raise DuplicateDeviceError(
                "A device with the same management IP or device_id is already registered."
            ) from exc
        except sqlite3.Error as exc:
            logger.error("Database error creating device: %s", exc)
            raise DatabaseError("Failed to persist registered device.") from exc

        detail = self.get_device_detail(record_id)
        if detail is None:
            raise DatabaseError("Newly created device record could not be loaded.")
        return detail

    def list_devices(self) -> list[DeviceListItemRecord]:
        """List all registered devices with their current health and sync status."""
        try:
            with self._db.read_connection() as conn:
                rows = conn.execute(
                    """
                    SELECT
                        d.id,
                        d.device_id,
                        d.management_ip,
                        d.created_at,
                        d.updated_at,
                        COALESCE(s.sync_status, ?) AS sync_status,
                        COALESCE(
                            (
                                SELECT h.status
                                FROM device_status_history h
                                WHERE h.device_record_id = d.id
                                ORDER BY h.id DESC
                                LIMIT 1
                            ),
                            ?
                        ) AS health_status
                    FROM devices d
                    LEFT JOIN device_sync_state s ON s.device_record_id = d.id
                    ORDER BY d.id ASC;
                    """,
                    (SYNC_STATUS_PENDING, HEALTH_STATUS_UNKNOWN),
                ).fetchall()
        except sqlite3.Error as exc:
            logger.error("Database error listing devices: %s", exc)
            raise DatabaseError("Failed to list devices.") from exc

        return [
            DeviceListItemRecord(
                id=int(row["id"]),
                device_id=row["device_id"],
                management_ip=row["management_ip"],
                health_status=row["health_status"],
                sync_status=row["sync_status"],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )
            for row in rows
        ]

    def get_device_detail(self, record_id: int) -> DeviceDetailRecord | None:
        """Fetch full device details, desired configuration, sync state, and latest health status."""
        try:
            with self._db.read_connection() as conn:
                device_row = conn.execute(
                    """
                    SELECT id, device_id, management_ip, created_at, updated_at
                    FROM devices
                    WHERE id = ?;
                    """,
                    (record_id,),
                ).fetchone()
                if device_row is None:
                    return None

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
                    (record_id,),
                ).fetchone()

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
                    (record_id,),
                ).fetchone()

                status_row = conn.execute(
                    """
                    SELECT status
                    FROM device_status_history
                    WHERE device_record_id = ?
                    ORDER BY id DESC
                    LIMIT 1;
                    """,
                    (record_id,),
                ).fetchone()
        except sqlite3.Error as exc:
            logger.error("Database error fetching device detail: %s", exc)
            raise DatabaseError("Failed to fetch device details.") from exc

        if config_row is None or sync_row is None:
            raise DatabaseError("Controller device state is incomplete.")

        return DeviceDetailRecord(
            device=self._row_to_device(device_row),
            configuration=self._row_to_config(config_row),
            sync_state=self._row_to_sync_state(sync_row),
            health_status=status_row["status"] if status_row is not None else HEALTH_STATUS_UNKNOWN,
        )

    def get_status_history(self, record_id: int) -> list[DeviceStatusHistoryRecord]:
        """Return status history entries for a device ordered oldest to newest."""
        try:
            with self._db.read_connection() as conn:
                rows = conn.execute(
                    """
                    SELECT id, device_record_id, previous_status, status, changed_at, reason
                    FROM device_status_history
                    WHERE device_record_id = ?
                    ORDER BY id ASC;
                    """,
                    (record_id,),
                ).fetchall()
        except sqlite3.Error as exc:
            logger.error("Database error reading status history: %s", exc)
            raise DatabaseError("Failed to fetch device status history.") from exc

        history: list[DeviceStatusHistoryRecord] = []
        prior_status: str | None = None
        for idx, row in enumerate(rows):
            current_status = row["status"]
            stored_prev = row["previous_status"]
            resolved_prev = stored_prev if stored_prev is not None else (prior_status if idx > 0 else None)
            history.append(
                DeviceStatusHistoryRecord(
                    id=int(row["id"]),
                    device_record_id=int(row["device_record_id"]),
                    status=current_status,
                    changed_at=row["changed_at"],
                    reason=row["reason"],
                    previous_status=resolved_prev,
                )
            )
            prior_status = current_status
        return history

    def get_status_transitions(self, record_id: int) -> list[DeviceStatusHistoryRecord]:
        """Return actual health status transitions for a device, newest first."""
        entries = self.get_status_history(record_id)
        transitions = [entry for entry in entries if entry.previous_status is not None]
        transitions.reverse()
        return transitions

    def list_devices_for_monitoring(self) -> list[DeviceMonitoringTarget]:
        """Fetch all registered devices along with current health, sync state, and version."""
        try:
            with self._db.read_connection() as conn:
                rows = conn.execute(
                    """
                    SELECT
                        d.id,
                        d.device_id,
                        d.management_ip,
                        COALESCE(s.sync_status, ?) AS sync_status,
                        COALESCE(c.config_version, 0) AS config_version,
                        COALESCE(
                            (
                                SELECT h.status
                                FROM device_status_history h
                                WHERE h.device_record_id = d.id
                                ORDER BY h.id DESC
                                LIMIT 1
                            ),
                            ?
                        ) AS health_status
                    FROM devices d
                    LEFT JOIN device_sync_state s ON s.device_record_id = d.id
                    LEFT JOIN device_configurations c ON c.device_record_id = d.id
                    ORDER BY d.id ASC;
                    """,
                    (SYNC_STATUS_PENDING, HEALTH_STATUS_UNKNOWN),
                ).fetchall()
        except sqlite3.Error as exc:
            logger.error("Database error listing devices for monitoring: %s", exc)
            raise DatabaseError("Failed to list devices for health monitoring.") from exc

        return [
            DeviceMonitoringTarget(
                id=int(row["id"]),
                device_id=row["device_id"],
                management_ip=row["management_ip"],
                health_status=row["health_status"],
                sync_status=row["sync_status"],
                config_version=int(row["config_version"]),
            )
            for row in rows
        ]

    def get_health_status(self, record_id: int) -> str | None:
        """Return the latest recorded health status for a device, or None if missing."""
        try:
            with self._db.read_connection() as conn:
                exists = conn.execute(
                    "SELECT id FROM devices WHERE id = ?;",
                    (record_id,),
                ).fetchone()
                if exists is None:
                    return None
                row = conn.execute(
                    """
                    SELECT status
                    FROM device_status_history
                    WHERE device_record_id = ?
                    ORDER BY id DESC
                    LIMIT 1;
                    """,
                    (record_id,),
                ).fetchone()
        except sqlite3.Error as exc:
            logger.error("Database error reading health status: %s", exc)
            raise DatabaseError("Failed to fetch device health status.") from exc

        return row["status"] if row is not None else HEALTH_STATUS_UNKNOWN

    def record_health_status_transition(
        self,
        record_id: int,
        new_status: str,
        reason: str,
    ) -> HealthTransitionRecord | None:
        """Atomically record a status transition in device_status_history if status changed."""
        now = utc_now_iso()
        try:
            with self._db.transaction() as conn:
                exists = conn.execute(
                    "SELECT id FROM devices WHERE id = ?;",
                    (record_id,),
                ).fetchone()
                if exists is None:
                    return None

                latest_row = conn.execute(
                    """
                    SELECT status
                    FROM device_status_history
                    WHERE device_record_id = ?
                    ORDER BY id DESC
                    LIMIT 1;
                    """,
                    (record_id,),
                ).fetchone()
                previous_status = (
                    latest_row["status"] if latest_row is not None else HEALTH_STATUS_UNKNOWN
                )

                if previous_status == new_status:
                    return HealthTransitionRecord(
                        device_record_id=record_id,
                        previous_status=previous_status,
                        new_status=new_status,
                        changed_at=now,
                        changed=False,
                    )

                formatted_reason = f"{previous_status} -> {new_status}: {reason}"
                conn.execute(
                    """
                    INSERT INTO device_status_history (
                        device_record_id,
                        previous_status,
                        status,
                        changed_at,
                        reason
                    )
                    VALUES (?, ?, ?, ?, ?);
                    """,
                    (record_id, previous_status, new_status, now, formatted_reason),
                )
                conn.execute(
                    "UPDATE devices SET updated_at = ? WHERE id = ?;",
                    (now, record_id),
                )
                return HealthTransitionRecord(
                    device_record_id=record_id,
                    previous_status=previous_status,
                    new_status=new_status,
                    changed_at=now,
                    changed=True,
                )
        except sqlite3.Error as exc:
            logger.error("Database error recording health transition: %s", exc)
            raise DatabaseError("Failed to record device health status transition.") from exc

    def touch_device_updated_at(self, record_id: int) -> DeviceDetailRecord | None:
        """Refresh updated_at metadata timestamp without altering immutable identity fields."""
        now = utc_now_iso()
        try:
            with self._db.transaction() as conn:
                cursor = conn.execute(
                    """
                    UPDATE devices
                    SET updated_at = ?
                    WHERE id = ?;
                    """,
                    (now, record_id),
                )
                if cursor.rowcount == 0:
                    return None
        except sqlite3.Error as exc:
            logger.error("Database error updating device metadata: %s", exc)
            raise DatabaseError("Failed to update device metadata.") from exc

        return self.get_device_detail(record_id)

    def delete_device(self, record_id: int) -> bool:
        """Delete a device and cascade-remove its configuration, sync state, and status history."""
        try:
            with self._db.transaction() as conn:
                cursor = conn.execute(
                    "DELETE FROM devices WHERE id = ?;",
                    (record_id,),
                )
                return cursor.rowcount > 0
        except sqlite3.Error as exc:
            logger.error("Database error deleting device: %s", exc)
            raise DatabaseError("Failed to delete device.") from exc

    def get_summary(self) -> ControllerSummaryRecord:
        """Compute aggregate device counts across health and synchronization statuses."""
        devices = self.list_devices()
        total = len(devices)
        online = sum(1 for d in devices if d.health_status == HEALTH_STATUS_ONLINE)
        offline = sum(1 for d in devices if d.health_status == HEALTH_STATUS_OFFLINE)
        unknown = sum(1 for d in devices if d.health_status == HEALTH_STATUS_UNKNOWN)
        in_sync = sum(1 for d in devices if d.sync_status == SYNC_STATUS_IN_SYNC)
        out_of_sync = sum(1 for d in devices if d.sync_status == SYNC_STATUS_OUT_OF_SYNC)
        pending = sum(1 for d in devices if d.sync_status == SYNC_STATUS_PENDING)

        return ControllerSummaryRecord(
            total_devices=total,
            online_devices=online,
            offline_devices=offline,
            unknown_devices=unknown,
            in_sync_devices=in_sync,
            out_of_sync_devices=out_of_sync,
            pending_devices=pending,
        )

    @staticmethod
    def _row_to_device(row: sqlite3.Row) -> DeviceRecord:
        return DeviceRecord(
            id=int(row["id"]),
            device_id=row["device_id"],
            management_ip=row["management_ip"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _row_to_config(row: sqlite3.Row) -> DeviceConfigurationRecord:
        return DeviceConfigurationRecord(
            id=int(row["id"]),
            device_record_id=int(row["device_record_id"]),
            device_name=row["device_name"],
            mac_address=row["mac_address"],
            ssid=row["ssid"],
            vlan_id=row["vlan_id"],
            location=row["location"],
            device_type=row["device_type"],
            config_version=int(row["config_version"]),
            last_config_update=row["last_config_update"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _row_to_sync_state(row: sqlite3.Row) -> DeviceSyncStateRecord:
        return DeviceSyncStateRecord(
            id=int(row["id"]),
            device_record_id=int(row["device_record_id"]),
            sync_status=row["sync_status"],
            last_sync_attempt=row["last_sync_attempt"],
            last_successful_sync=row["last_successful_sync"],
            last_error=row["last_error"],
        )
