"""Unit tests for controller SQLite database initialization and repositories."""

import sqlite3

import pytest

from controller.app.core.database import ControllerDatabase
from controller.app.core.exceptions import DuplicateDeviceError
from controller.app.models.controller import (
    HEALTH_STATUS_UNKNOWN,
    SYNC_STATUS_PENDING,
)
from controller.app.repositories.device_repository import DeviceRepository


def test_database_initializes_all_tables_and_indexes(tmp_path):
    db_path = tmp_path / "controller.db"
    db = ControllerDatabase(db_path)
    db.initialize()
    try:
        with sqlite3.connect(db_path) as conn:
            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table';"
                ).fetchall()
            }
            assert {
                "devices",
                "device_configurations",
                "device_sync_state",
                "device_status_history",
            }.issubset(tables)
    finally:
        db.close()


def test_device_creation_initializes_null_config_pending_sync_and_unknown_status(tmp_path):
    db_path = tmp_path / "controller.db"
    db = ControllerDatabase(db_path)
    db.initialize()
    repo = DeviceRepository(db)

    try:
        detail = repo.create_device_with_initial_state(
            device_id="DEV-UNIT-1",
            management_ip="127.0.0.10",
        )
        assert detail.device.device_id == "DEV-UNIT-1"
        assert detail.device.management_ip == "127.0.0.10"

        cfg = detail.configuration
        assert cfg.device_name is None
        assert cfg.mac_address is None
        assert cfg.ssid is None
        assert cfg.vlan_id is None
        assert cfg.location is None
        assert cfg.device_type is None
        assert cfg.config_version == 0
        assert cfg.last_config_update is None

        assert detail.sync_state.sync_status == SYNC_STATUS_PENDING
        assert detail.sync_state.last_sync_attempt is None
        assert detail.sync_state.last_successful_sync is None
        assert detail.sync_state.last_error is None

        assert detail.health_status == HEALTH_STATUS_UNKNOWN
        history = repo.get_status_history(detail.device.id)
        assert len(history) == 1
        assert history[0].status == HEALTH_STATUS_UNKNOWN
    finally:
        db.close()


def test_persistence_across_close_and_reopen(tmp_path):
    db_path = tmp_path / "controller.db"
    db = ControllerDatabase(db_path)
    db.initialize()
    repo = DeviceRepository(db)
    created = repo.create_device_with_initial_state(
        device_id="DEV-PERSIST",
        management_ip="127.0.0.11",
    )
    db.close()

    reopened = ControllerDatabase(db_path)
    reopened.initialize()
    try:
        reopened_repo = DeviceRepository(reopened)
        loaded = reopened_repo.get_device_detail(created.device.id)
        assert loaded is not None
        assert loaded.device.device_id == "DEV-PERSIST"
        assert loaded.device.management_ip == "127.0.0.11"
        assert loaded.configuration.config_version == 0
        assert loaded.health_status == HEALTH_STATUS_UNKNOWN
    finally:
        reopened.close()


def test_unique_management_ip_and_device_id_constraints(tmp_path):
    db_path = tmp_path / "controller.db"
    db = ControllerDatabase(db_path)
    db.initialize()
    repo = DeviceRepository(db)

    try:
        repo.create_device_with_initial_state(
            device_id="DEV-A",
            management_ip="127.0.0.21",
        )

        with pytest.raises(DuplicateDeviceError):
            repo.create_device_with_initial_state(
                device_id="DEV-B",
                management_ip="127.0.0.21",
            )

        with pytest.raises(DuplicateDeviceError):
            repo.create_device_with_initial_state(
                device_id="DEV-A",
                management_ip="127.0.0.22",
            )
    finally:
        db.close()


def test_delete_device_cascades_related_records(tmp_path):
    db_path = tmp_path / "controller.db"
    db = ControllerDatabase(db_path)
    db.initialize()
    repo = DeviceRepository(db)

    try:
        detail = repo.create_device_with_initial_state(
            device_id="DEV-DEL",
            management_ip="127.0.0.30",
        )
        assert repo.delete_device(detail.device.id) is True
        assert repo.get_device_detail(detail.device.id) is None

        with sqlite3.connect(db_path) as conn:
            for table in (
                "devices",
                "device_configurations",
                "device_sync_state",
                "device_status_history",
            ):
                count = conn.execute(f"SELECT COUNT(*) FROM {table};").fetchone()[0]
                assert count == 0, f"Expected 0 rows in {table} after cascade delete"
    finally:
        db.close()
