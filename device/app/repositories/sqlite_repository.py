"""SQLite persistence repository for the simulated network device."""

from datetime import datetime, timezone
import logging
from pathlib import Path
import sqlite3
import threading

from device.app.core.exceptions import DeviceIdentityMismatchError, PersistenceError
from device.app.models.device import (
    AppliedConfiguration,
    ApplyConfigResult,
    DeviceIdentity,
)


logger = logging.getLogger("device.repository")


def _utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class SQLiteDeviceRepository:
    """Thread-safe SQLite repository managing identity and applied configuration."""

    def __init__(self, database_path: Path | str) -> None:
        self._db_path = Path(database_path)
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None

    @property
    def database_path(self) -> Path:
        """Return configured SQLite database file path."""
        return self._db_path

    def _get_connection(self) -> sqlite3.Connection:
        if self._conn is None:
            raise PersistenceError("SQLite repository has not been initialized.")
        return self._conn

    def initialize(self, identity: DeviceIdentity) -> None:
        """Create schema if absent, verify/store device identity, and ensure initial config row."""
        with self._lock:
            try:
                self._db_path.parent.mkdir(parents=True, exist_ok=True)
                self._conn = sqlite3.connect(
                    str(self._db_path),
                    timeout=30.0,
                    isolation_level=None,
                    check_same_thread=False,
                )
                self._conn.row_factory = sqlite3.Row
                self._conn.execute("PRAGMA busy_timeout = 5000;")
                self._conn.execute("PRAGMA synchronous = FULL;")

                self._conn.execute("BEGIN IMMEDIATE;")
                try:
                    self._conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS device_identity (
                            device_id TEXT PRIMARY KEY,
                            management_ip TEXT NOT NULL,
                            created_at TEXT NOT NULL
                        );
                        """
                    )
                    self._conn.execute(
                        """
                        CREATE TRIGGER IF NOT EXISTS enforce_single_device_identity
                        BEFORE INSERT ON device_identity
                        WHEN (SELECT COUNT(*) FROM device_identity) >= 1
                        BEGIN
                            SELECT RAISE(ABORT, 'device_identity permits only one device per database');
                        END;
                        """
                    )
                    self._conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS applied_configuration (
                            id INTEGER PRIMARY KEY CHECK (id = 1),
                            device_name TEXT NULL,
                            mac_address TEXT NULL,
                            ssid TEXT NULL,
                            vlan_id INTEGER NULL,
                            location TEXT NULL,
                            device_type TEXT NULL,
                            config_version INTEGER NOT NULL DEFAULT 0,
                            last_config_update TEXT NULL
                        );
                        """
                    )

                    identity_rows = self._conn.execute(
                        "SELECT device_id, management_ip, created_at FROM device_identity;"
                    ).fetchall()

                    if len(identity_rows) == 0:
                        created_at = identity.created_at or _utc_now_iso()
                        self._conn.execute(
                            """
                            INSERT INTO device_identity (device_id, management_ip, created_at)
                            VALUES (?, ?, ?);
                            """,
                            (identity.device_id, identity.management_ip, created_at),
                        )
                    elif len(identity_rows) == 1:
                        stored = identity_rows[0]
                        if (
                            stored["device_id"] != identity.device_id
                            or stored["management_ip"] != identity.management_ip
                        ):
                            raise DeviceIdentityMismatchError(
                                "Database identity does not match runtime configuration."
                            )
                    else:
                        raise DeviceIdentityMismatchError(
                            "Database contains multiple device identities."
                        )

                    config_row = self._conn.execute(
                        "SELECT id FROM applied_configuration WHERE id = 1;"
                    ).fetchone()
                    if config_row is None:
                        self._conn.execute(
                            """
                            INSERT INTO applied_configuration (
                                id,
                                device_name,
                                mac_address,
                                ssid,
                                vlan_id,
                                location,
                                device_type,
                                config_version,
                                last_config_update
                            )
                            VALUES (1, NULL, NULL, NULL, NULL, NULL, NULL, 0, NULL);
                            """
                        )

                    self._conn.execute("COMMIT;")
                except Exception:
                    if self._conn.in_transaction:
                        self._conn.execute("ROLLBACK;")
                    raise
            except DeviceIdentityMismatchError:
                self.close()
                raise
            except sqlite3.Error as exc:
                self.close()
                logger.error("Failed to initialize SQLite database: %s", exc)
                raise PersistenceError("Failed to initialize device SQLite database.") from exc

    def close(self) -> None:
        """Close the SQLite database connection if open."""
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                finally:
                    self._conn = None

    def get_identity(self) -> DeviceIdentity:
        """Fetch the persisted device identity."""
        with self._lock:
            conn = self._get_connection()
            try:
                rows = conn.execute(
                    "SELECT device_id, management_ip, created_at FROM device_identity;"
                ).fetchall()
            except sqlite3.Error as exc:
                logger.error("Failed to read device identity: %s", exc)
                raise PersistenceError("Failed to read device identity from database.") from exc

            if len(rows) != 1:
                raise DeviceIdentityMismatchError(
                    f"Expected exactly 1 device_identity row, found {len(rows)}."
                )

            row = rows[0]
            return DeviceIdentity(
                device_id=row["device_id"],
                management_ip=row["management_ip"],
                created_at=row["created_at"],
            )

    def get_applied_configuration(self) -> AppliedConfiguration:
        """Fetch the currently applied configuration from SQLite."""
        with self._lock:
            conn = self._get_connection()
            try:
                row = conn.execute(
                    """
                    SELECT
                        device_name,
                        mac_address,
                        ssid,
                        vlan_id,
                        location,
                        device_type,
                        config_version,
                        last_config_update
                    FROM applied_configuration
                    WHERE id = 1;
                    """
                ).fetchone()
            except sqlite3.Error as exc:
                logger.error("Failed to read applied configuration: %s", exc)
                raise PersistenceError(
                    "Failed to read applied configuration from database."
                ) from exc

            if row is None:
                raise PersistenceError("Applied configuration record is missing.")

            return self._row_to_config(row)

    def apply_configuration(self, candidate: AppliedConfiguration) -> ApplyConfigResult:
        """Atomically validate version progression and persist configuration."""
        with self._lock:
            conn = self._get_connection()
            try:
                conn.execute("BEGIN IMMEDIATE;")
                try:
                    row = conn.execute(
                        """
                        SELECT
                            device_name,
                            mac_address,
                            ssid,
                            vlan_id,
                            location,
                            device_type,
                            config_version,
                            last_config_update
                        FROM applied_configuration
                        WHERE id = 1;
                        """
                    ).fetchone()
                    if row is None:
                        raise PersistenceError("Applied configuration record is missing.")

                    current = self._row_to_config(row)
                    current_version = current.config_version

                    if candidate.config_version < current_version:
                        conn.execute("ROLLBACK;")
                        return ApplyConfigResult(
                            success=False,
                            applied_version=current_version,
                            message=(
                                f"Rejected stale configuration version {candidate.config_version}; "
                                f"current applied version is {current_version}."
                            ),
                        )

                    if candidate.config_version == current_version:
                        conn.execute("ROLLBACK;")
                        if candidate.settings_tuple() == current.settings_tuple():
                            return ApplyConfigResult(
                                success=True,
                                applied_version=current_version,
                                message=(
                                    f"Configuration version {current_version} is already applied."
                                ),
                            )
                        return ApplyConfigResult(
                            success=False,
                            applied_version=current_version,
                            message=(
                                f"Configuration version {current_version} is already applied "
                                "with different settings."
                            ),
                        )

                    update_timestamp = candidate.last_config_update or _utc_now_iso()
                    cursor = conn.execute(
                        """
                        UPDATE applied_configuration
                        SET
                            device_name = ?,
                            mac_address = ?,
                            ssid = ?,
                            vlan_id = ?,
                            location = ?,
                            device_type = ?,
                            config_version = ?,
                            last_config_update = ?
                        WHERE id = 1;
                        """,
                        (
                            candidate.device_name,
                            candidate.mac_address,
                            candidate.ssid,
                            candidate.vlan_id,
                            candidate.location,
                            candidate.device_type,
                            candidate.config_version,
                            update_timestamp,
                        ),
                    )
                    if cursor.rowcount != 1:
                        raise PersistenceError(
                            "Expected to update exactly 1 applied_configuration row."
                        )

                    conn.execute("COMMIT;")
                    return ApplyConfigResult(
                        success=True,
                        applied_version=candidate.config_version,
                        message=f"Configuration version {candidate.config_version} applied.",
                    )
                except Exception:
                    if conn.in_transaction:
                        conn.execute("ROLLBACK;")
                    raise
            except PersistenceError:
                raise
            except sqlite3.Error as exc:
                logger.error("SQLite error while applying configuration: %s", exc)
                raise PersistenceError("Database failure while applying configuration.") from exc

    @staticmethod
    def _row_to_config(row: sqlite3.Row) -> AppliedConfiguration:
        return AppliedConfiguration(
            device_name=row["device_name"],
            mac_address=row["mac_address"],
            ssid=row["ssid"],
            vlan_id=row["vlan_id"],
            location=row["location"],
            device_type=row["device_type"],
            config_version=int(row["config_version"]),
            last_config_update=row["last_config_update"],
        )
