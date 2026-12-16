"""SQLite connection and schema lifecycle management for the controller."""

from contextlib import contextmanager
import logging
from pathlib import Path
import sqlite3
import threading
from typing import Iterator

from controller.app.core.exceptions import DatabaseError


logger = logging.getLogger("controller.database")


class ControllerDatabase:
    """Thread-safe SQLite database wrapper with schema initialization and transactions."""

    def __init__(self, database_path: Path | str) -> None:
        self._db_path = Path(database_path)
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None

    @property
    def database_path(self) -> Path:
        """Return configured SQLite database file path."""
        return self._db_path

    def initialize(self) -> None:
        """Open SQLite connection and create required tables/indexes if absent."""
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
                self._conn.execute("PRAGMA foreign_keys = ON;")
                self._conn.execute("PRAGMA busy_timeout = 5000;")
                self._conn.execute("PRAGMA synchronous = FULL;")

                self._conn.execute("BEGIN IMMEDIATE;")
                try:
                    self._conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS devices (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            device_id TEXT UNIQUE NOT NULL,
                            management_ip TEXT UNIQUE NOT NULL,
                            created_at TEXT NOT NULL,
                            updated_at TEXT NOT NULL
                        );
                        """
                    )
                    self._conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS device_configurations (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            device_record_id INTEGER UNIQUE NOT NULL,
                            device_name TEXT NULL,
                            mac_address TEXT NULL,
                            ssid TEXT NULL,
                            vlan_id INTEGER NULL,
                            location TEXT NULL,
                            device_type TEXT NULL,
                            config_version INTEGER NOT NULL DEFAULT 0,
                            last_config_update TEXT NULL,
                            updated_at TEXT NOT NULL,
                            FOREIGN KEY (device_record_id) REFERENCES devices(id) ON DELETE CASCADE
                        );
                        """
                    )
                    self._conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS device_sync_state (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            device_record_id INTEGER UNIQUE NOT NULL,
                            sync_status TEXT NOT NULL,
                            last_sync_attempt TEXT NULL,
                            last_successful_sync TEXT NULL,
                            last_error TEXT NULL,
                            FOREIGN KEY (device_record_id) REFERENCES devices(id) ON DELETE CASCADE
                        );
                        """
                    )
                    self._conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS device_status_history (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            device_record_id INTEGER NOT NULL,
                            previous_status TEXT NULL,
                            status TEXT NOT NULL,
                            changed_at TEXT NOT NULL,
                            reason TEXT NULL,
                            FOREIGN KEY (device_record_id) REFERENCES devices(id) ON DELETE CASCADE
                        );
                        """
                    )
                    existing_cols = {
                        row["name"]
                        for row in self._conn.execute(
                            "PRAGMA table_info(device_status_history);"
                        ).fetchall()
                    }
                    if "previous_status" not in existing_cols:
                        self._conn.execute(
                            "ALTER TABLE device_status_history ADD COLUMN previous_status TEXT NULL;"
                        )
                    self._conn.execute(
                        """
                        CREATE INDEX IF NOT EXISTS idx_device_status_history_device_id
                        ON device_status_history (device_record_id, id DESC);
                        """
                    )
                    self._conn.execute(
                        """
                        CREATE INDEX IF NOT EXISTS idx_device_sync_state_status
                        ON device_sync_state (sync_status);
                        """
                    )
                    self._conn.execute("COMMIT;")
                except Exception:
                    if self._conn.in_transaction:
                        self._conn.execute("ROLLBACK;")
                    raise
            except sqlite3.Error as exc:
                self.close()
                logger.error("Failed to initialize controller SQLite database: %s", exc)
                raise DatabaseError("Failed to initialize controller SQLite database.") from exc

    def close(self) -> None:
        """Close the SQLite connection if open."""
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                finally:
                    self._conn = None

    def _require_connection(self) -> sqlite3.Connection:
        if self._conn is None:
            raise DatabaseError("Controller database has not been initialized.")
        return self._conn

    @contextmanager
    def read_connection(self) -> Iterator[sqlite3.Connection]:
        """Yield thread-locked connection for read queries."""
        with self._lock:
            yield self._require_connection()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Execute an atomic SQLite transaction with automatic rollback on error."""
        with self._lock:
            conn = self._require_connection()
            try:
                conn.execute("BEGIN IMMEDIATE;")
                yield conn
                conn.execute("COMMIT;")
            except sqlite3.Error:
                if conn.in_transaction:
                    conn.execute("ROLLBACK;")
                raise
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK;")
                raise
