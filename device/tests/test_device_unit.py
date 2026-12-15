"""Unit tests for simulated device configuration, repository, and service logic."""

import sqlite3
from unittest.mock import patch

import pytest

from device.app.core.config import DeviceConfig
from device.app.core.exceptions import (
    DeviceConfigError,
    DeviceIdentityMismatchError,
    InvalidConfigurationError,
    PersistenceError,
)
from device.app.models.device import AppliedConfiguration, DeviceIdentity
from device.app.repositories.sqlite_repository import SQLiteDeviceRepository
from device.app.services.device_service import DeviceService


def _make_config(db_path, device_id="DEVICE_001", management_ip="192.168.10.101", grpc_port=50051):
    return DeviceConfig(
        device_id=device_id,
        management_ip=management_ip,
        grpc_port=grpc_port,
        database_path=db_path,
    )


def test_startup_requires_device_id(tmp_path):
    with pytest.raises(DeviceConfigError, match="DEVICE_ID"):
        DeviceConfig.from_env(
            {
                "MANAGEMENT_IP": "192.168.10.101",
                "DEVICE_DATABASE_PATH": str(tmp_path / "dev.db"),
            }
        )

    with pytest.raises(DeviceConfigError, match="DEVICE_ID"):
        DeviceConfig.from_env(
            {
                "DEVICE_ID": "   ",
                "MANAGEMENT_IP": "192.168.10.101",
                "DEVICE_DATABASE_PATH": str(tmp_path / "dev.db"),
            }
        )


def test_startup_requires_management_ip(tmp_path):
    with pytest.raises(DeviceConfigError, match="MANAGEMENT_IP"):
        DeviceConfig.from_env(
            {
                "DEVICE_ID": "DEVICE_001",
                "DEVICE_DATABASE_PATH": str(tmp_path / "dev.db"),
            }
        )


@pytest.mark.parametrize(
    "bad_ip",
    [
        "not-an-ip",
        "999.168.1.1",
        "192.168.1",
        "::1",
        "2001:db8::1",
        "192.168.1.1/24",
    ],
)
def test_invalid_management_ip_is_rejected(tmp_path, bad_ip):
    with pytest.raises(DeviceConfigError, match="IPv4"):
        DeviceConfig.from_env(
            {
                "DEVICE_ID": "DEVICE_001",
                "MANAGEMENT_IP": bad_ip,
                "DEVICE_DATABASE_PATH": str(tmp_path / "dev.db"),
            }
        )


def test_in_memory_database_rejected_in_config():
    with pytest.raises(DeviceConfigError, match="In-memory"):
        DeviceConfig.from_env(
            {
                "DEVICE_ID": "DEVICE_001",
                "MANAGEMENT_IP": "192.168.10.101",
                "DEVICE_DATABASE_PATH": ":memory:",
            }
        )


def test_default_grpc_port_and_valid_env(tmp_path):
    cfg = DeviceConfig.from_env(
        {
            "DEVICE_ID": "DEVICE_001",
            "MANAGEMENT_IP": "192.168.10.101",
            "DEVICE_DATABASE_PATH": str(tmp_path / "dev.db"),
        }
    )
    assert cfg.device_id == "DEVICE_001"
    assert cfg.management_ip == "192.168.10.101"
    assert cfg.grpc_port == 50051


def test_repository_initializes_identity_and_null_config_and_enforces_single_device(tmp_path):
    db_path = tmp_path / "device.db"
    repo = SQLiteDeviceRepository(db_path)
    repo.initialize(DeviceIdentity(device_id="DEVICE_001", management_ip="192.168.10.101"))

    try:
        identity = repo.get_identity()
        assert identity.device_id == "DEVICE_001"
        assert identity.management_ip == "192.168.10.101"
        assert identity.created_at is not None

        cfg = repo.get_applied_configuration()
        assert cfg.device_name is None
        assert cfg.mac_address is None
        assert cfg.ssid is None
        assert cfg.vlan_id is None
        assert cfg.location is None
        assert cfg.device_type is None
        assert cfg.config_version == 0
        assert cfg.last_config_update is None

        # Verify SQLite row directly stores SQL NULLs.
        with sqlite3.connect(db_path) as raw_conn:
            row = raw_conn.execute(
                "SELECT device_name, mac_address, ssid, vlan_id, location, device_type, config_version, last_config_update FROM applied_configuration WHERE id = 1;"
            ).fetchone()
            assert row == (None, None, None, None, None, None, 0, None)

            with pytest.raises(sqlite3.IntegrityError):
                raw_conn.execute(
                    "INSERT INTO device_identity (device_id, management_ip, created_at) VALUES (?, ?, ?);",
                    ("DEVICE_002", "192.168.10.102", "2026-12-15T00:00:00Z"),
                )
    finally:
        repo.close()

    # Restarting with a different identity against the same DB must fail.
    mismatched_repo = SQLiteDeviceRepository(db_path)
    with pytest.raises(DeviceIdentityMismatchError):
        mismatched_repo.initialize(
            DeviceIdentity(device_id="DEVICE_002", management_ip="192.168.10.102")
        )


def test_apply_configuration_persists_fields_and_nulls_and_survives_reopen(tmp_path):
    db_path = tmp_path / "device.db"
    cfg = _make_config(db_path)
    repo = SQLiteDeviceRepository(db_path)
    repo.initialize(DeviceIdentity(cfg.device_id, cfg.management_ip))
    service = DeviceService(cfg, repo)

    result = service.apply_configuration(
        device_name="AP-Lobby-1",
        ssid="Corp-WLAN",
        vlan_id=100,
        config_version=1,
    )
    assert result.success is True
    assert result.applied_version == 1

    # Verify raw SQLite NULLs for omitted fields.
    with sqlite3.connect(db_path) as raw_conn:
        row = raw_conn.execute(
            "SELECT device_name, mac_address, ssid, vlan_id, location, device_type, config_version, last_config_update FROM applied_configuration WHERE id = 1;"
        ).fetchone()
        assert row[0] == "AP-Lobby-1"
        assert row[1] is None
        assert row[2] == "Corp-WLAN"
        assert row[3] == 100
        assert row[4] is None
        assert row[5] is None
        assert row[6] == 1
        assert row[7] is not None

    repo.close()

    # Reopen repository to verify persistence across restarts.
    reopened = SQLiteDeviceRepository(db_path)
    reopened.initialize(DeviceIdentity(cfg.device_id, cfg.management_ip))
    try:
        reopened_service = DeviceService(cfg, reopened)
        persisted = reopened_service.get_configuration()
        assert persisted.device_name == "AP-Lobby-1"
        assert persisted.mac_address is None
        assert persisted.ssid == "Corp-WLAN"
        assert persisted.vlan_id == 100
        assert persisted.location is None
        assert persisted.device_type is None
        assert persisted.config_version == 1
        assert persisted.last_config_update is not None
    finally:
        reopened.close()


def test_version_handling_rejects_older_and_handles_repeated_same_version(tmp_path):
    db_path = tmp_path / "device.db"
    cfg = _make_config(db_path)
    repo = SQLiteDeviceRepository(db_path)
    repo.initialize(DeviceIdentity(cfg.device_id, cfg.management_ip))
    service = DeviceService(cfg, repo)

    try:
        res_v2 = service.apply_configuration(
            device_name="AP-1",
            ssid="Main-WiFi",
            vlan_id=50,
            config_version=2,
        )
        assert res_v2.success is True
        assert res_v2.applied_version == 2
        first_timestamp = service.get_configuration().last_config_update

        # Repeating exact same version + settings is idempotent and does not duplicate rows.
        res_repeat = service.apply_configuration(
            device_name="AP-1",
            ssid="Main-WiFi",
            vlan_id=50,
            config_version=2,
        )
        assert res_repeat.success is True
        assert res_repeat.applied_version == 2
        assert service.get_configuration().last_config_update == first_timestamp

        # Repeating same version with conflicting settings is rejected safely.
        res_conflict = service.apply_configuration(
            device_name="AP-1",
            ssid="Different-WiFi",
            vlan_id=50,
            config_version=2,
        )
        assert res_conflict.success is False
        assert res_conflict.applied_version == 2
        assert service.get_configuration().ssid == "Main-WiFi"

        # Older version is rejected without modifying persisted configuration.
        res_stale = service.apply_configuration(
            device_name="Old-AP",
            ssid="Old-WiFi",
            vlan_id=10,
            config_version=1,
        )
        assert res_stale.success is False
        assert res_stale.applied_version == 2
        current = service.get_configuration()
        assert current.device_name == "AP-1"
        assert current.ssid == "Main-WiFi"
        assert current.vlan_id == 50
        assert current.config_version == 2

        with sqlite3.connect(db_path) as raw_conn:
            count = raw_conn.execute("SELECT COUNT(*) FROM applied_configuration;").fetchone()[0]
            assert count == 1
    finally:
        repo.close()


def test_invalid_inputs_do_not_corrupt_existing_configuration(tmp_path):
    db_path = tmp_path / "device.db"
    cfg = _make_config(db_path)
    repo = SQLiteDeviceRepository(db_path)
    repo.initialize(DeviceIdentity(cfg.device_id, cfg.management_ip))
    service = DeviceService(cfg, repo)

    try:
        service.apply_configuration(
            device_name="AP-Core",
            ssid="Corp",
            vlan_id=100,
            config_version=1,
        )

        with pytest.raises(InvalidConfigurationError):
            service.apply_configuration(ssid="Corp", config_version=0)

        with pytest.raises(InvalidConfigurationError):
            service.apply_configuration(ssid="Corp", config_version=-5)

        with pytest.raises(InvalidConfigurationError):
            service.apply_configuration(ssid="Corp", vlan_id=0, config_version=2)

        with pytest.raises(InvalidConfigurationError):
            service.apply_configuration(ssid="Corp", vlan_id=4095, config_version=2)

        with pytest.raises(InvalidConfigurationError):
            service.apply_configuration(ssid="   ", config_version=2)

        # Existing persisted configuration must remain intact.
        current = service.get_configuration()
        assert current.device_name == "AP-Core"
        assert current.ssid == "Corp"
        assert current.vlan_id == 100
        assert current.config_version == 1
    finally:
        repo.close()


def test_database_failure_does_not_acknowledge_or_corrupt_configuration(tmp_path):
    db_path = tmp_path / "device.db"
    cfg = _make_config(db_path)
    repo = SQLiteDeviceRepository(db_path)
    repo.initialize(DeviceIdentity(cfg.device_id, cfg.management_ip))
    service = DeviceService(cfg, repo)

    try:
        service.apply_configuration(ssid="Stable-WLAN", config_version=1)

        with patch.object(
            repo,
            "apply_configuration",
            side_effect=PersistenceError("Simulated disk write failure"),
        ):
            with pytest.raises(PersistenceError):
                service.apply_configuration(ssid="Broken-WLAN", config_version=2)

        current = service.get_configuration()
        assert current.ssid == "Stable-WLAN"
        assert current.config_version == 1
    finally:
        repo.close()
