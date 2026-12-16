"""Unit tests for HealthMonitorService, failure tracking, history, and auto re-sync."""

import asyncio
from datetime import datetime
import threading
import time
from unittest.mock import MagicMock

import pytest

from controller.app.core.config import ControllerConfig
from controller.app.core.database import ControllerDatabase
from controller.app.core.exceptions import ControllerConfigError, DeviceCommunicationError
from controller.app.grpc.device_client import RemoteApplyResult, RemoteEchoResult
from controller.app.models.controller import (
    HEALTH_STATUS_OFFLINE,
    HEALTH_STATUS_ONLINE,
    HEALTH_STATUS_UNKNOWN,
    SYNC_STATUS_IN_SYNC,
    SYNC_STATUS_OUT_OF_SYNC,
)
from controller.app.monitoring.health_monitor import HealthMonitorService
from controller.app.repositories.configuration_repository import ConfigurationRepository
from controller.app.repositories.device_repository import DeviceRepository
from controller.app.services.configuration_service import ConfigurationService


def _setup_controller(tmp_path):
    db_path = tmp_path / "monitor_unit.db"
    db = ControllerDatabase(db_path)
    db.initialize()
    device_repo = DeviceRepository(db)
    config_repo = ConfigurationRepository(db)
    grpc_client = MagicMock()
    grpc_client.timeout_seconds = 5.0
    config_service = ConfigurationService(device_repo, config_repo, grpc_client)
    return db, device_repo, config_repo, grpc_client, config_service


def test_monitoring_config_defaults_and_validation(tmp_path):
    cfg = ControllerConfig.from_env(
        {"CONTROLLER_DATABASE_PATH": str(tmp_path / "c.db")}
    )
    assert cfg.health_check_interval_seconds == 60.0
    assert cfg.health_check_failure_threshold == 2
    assert cfg.grpc_timeout_seconds == 5.0

    custom = ControllerConfig.from_env(
        {
            "CONTROLLER_DATABASE_PATH": str(tmp_path / "c.db"),
            "HEALTH_CHECK_INTERVAL_SECONDS": "15.5",
            "HEALTH_CHECK_FAILURE_THRESHOLD": "3",
            "GRPC_TIMEOUT_SECONDS": "2.5",
        }
    )
    assert custom.health_check_interval_seconds == 15.5
    assert custom.health_check_failure_threshold == 3
    assert custom.grpc_timeout_seconds == 2.5

    for bad_interval in ("0", "-5", "abc"):
        with pytest.raises(ControllerConfigError, match="HEALTH_CHECK_INTERVAL_SECONDS"):
            ControllerConfig.from_env(
                {
                    "CONTROLLER_DATABASE_PATH": str(tmp_path / "c.db"),
                    "HEALTH_CHECK_INTERVAL_SECONDS": bad_interval,
                }
            )

    for bad_threshold in ("0", "-2", "two"):
        with pytest.raises(ControllerConfigError, match="HEALTH_CHECK_FAILURE_THRESHOLD"):
            ControllerConfig.from_env(
                {
                    "CONTROLLER_DATABASE_PATH": str(tmp_path / "c.db"),
                    "HEALTH_CHECK_FAILURE_THRESHOLD": bad_threshold,
                }
            )


def test_health_detection_transitions_failure_threshold_and_no_duplicate_history(tmp_path):
    db, device_repo, _config_repo, grpc_client, config_service = _setup_controller(tmp_path)
    try:
        dev = device_repo.create_device_with_initial_state(
            device_id="AP-01",
            management_ip="127.0.0.10",
        )
        rec_id = dev.device.id

        monitor = HealthMonitorService(
            device_repository=device_repo,
            configuration_service=config_service,
            grpc_client=grpc_client,
            interval_seconds=60.0,
            failure_threshold=2,
        )

        # 1. Successful Echo transitions UNKNOWN -> ONLINE
        grpc_client.echo.return_value = RemoteEchoResult(
            request_id="r1", device_id="AP-01", success=True, timestamp="2026-12-16T10:00:00Z"
        )
        asyncio.run(monitor.run_cycle())
        assert device_repo.get_health_status(rec_id) == HEALTH_STATUS_ONLINE
        assert monitor.get_failure_count(rec_id) == 0

        # Repeated success does NOT create duplicate history row
        asyncio.run(monitor.run_cycle())
        history = device_repo.get_status_history(rec_id)
        assert [h.status for h in history] == [HEALTH_STATUS_UNKNOWN, HEALTH_STATUS_ONLINE]

        # 2. First consecutive failure retains ONLINE and sets counter=1
        grpc_client.echo.side_effect = DeviceCommunicationError("Connection refused")
        asyncio.run(monitor.run_cycle())
        assert device_repo.get_health_status(rec_id) == HEALTH_STATUS_ONLINE
        assert monitor.get_failure_count(rec_id) == 1
        assert len(device_repo.get_status_history(rec_id)) == 2

        # 3. Second consecutive failure transitions ONLINE -> OFFLINE
        asyncio.run(monitor.run_cycle())
        assert device_repo.get_health_status(rec_id) == HEALTH_STATUS_OFFLINE
        assert monitor.get_failure_count(rec_id) == 2

        # 4. Third consecutive failure stays OFFLINE without duplicate transition row
        asyncio.run(monitor.run_cycle())
        assert device_repo.get_health_status(rec_id) == HEALTH_STATUS_OFFLINE
        assert monitor.get_failure_count(rec_id) == 3
        history = device_repo.get_status_history(rec_id)
        assert [h.status for h in history] == [
            HEALTH_STATUS_UNKNOWN,
            HEALTH_STATUS_ONLINE,
            HEALTH_STATUS_OFFLINE,
        ]

        # 5. Recovery resets counter to 0 and records OFFLINE -> ONLINE
        grpc_client.echo.side_effect = None
        grpc_client.echo.return_value = RemoteEchoResult(
            request_id="r5", device_id="AP-01", success=True, timestamp="2026-12-16T10:05:00Z"
        )
        asyncio.run(monitor.run_cycle())
        assert device_repo.get_health_status(rec_id) == HEALTH_STATUS_ONLINE
        assert monitor.get_failure_count(rec_id) == 0

        history = device_repo.get_status_history(rec_id)
        assert [h.status for h in history] == [
            HEALTH_STATUS_UNKNOWN,
            HEALTH_STATUS_ONLINE,
            HEALTH_STATUS_OFFLINE,
            HEALTH_STATUS_ONLINE,
        ]
        assert history[-1].previous_status == HEALTH_STATUS_OFFLINE
        for entry in history:
            datetime.fromisoformat(entry.changed_at.replace("Z", "+00:00"))
    finally:
        db.close()


def test_first_failure_from_unknown_retains_unknown_until_threshold(tmp_path):
    db, device_repo, _config_repo, grpc_client, config_service = _setup_controller(tmp_path)
    try:
        dev = device_repo.create_device_with_initial_state(
            device_id="AP-UNK",
            management_ip="127.0.0.15",
        )
        monitor = HealthMonitorService(
            device_repository=device_repo,
            configuration_service=config_service,
            grpc_client=grpc_client,
            interval_seconds=60.0,
            failure_threshold=2,
        )
        grpc_client.echo.side_effect = DeviceCommunicationError("Timeout")

        asyncio.run(monitor.run_cycle())
        assert device_repo.get_health_status(dev.device.id) == HEALTH_STATUS_UNKNOWN
        assert monitor.get_failure_count(dev.device.id) == 1

        asyncio.run(monitor.run_cycle())
        assert device_repo.get_health_status(dev.device.id) == HEALTH_STATUS_OFFLINE
        assert monitor.get_failure_count(dev.device.id) == 2
    finally:
        db.close()


def test_multiple_devices_independent_counters_and_exception_isolation(tmp_path):
    db, device_repo, _config_repo, grpc_client, config_service = _setup_controller(tmp_path)
    try:
        d1 = device_repo.create_device_with_initial_state(
            device_id="AP-1", management_ip="127.0.0.11"
        )
        d2 = device_repo.create_device_with_initial_state(
            device_id="AP-2", management_ip="127.0.0.12"
        )
        d3 = device_repo.create_device_with_initial_state(
            device_id="AP-3", management_ip="127.0.0.13"
        )

        def echo_side_effect(ip):
            if ip == "127.0.0.11":
                return RemoteEchoResult("req", "AP-1", True, "2026-12-16T10:00:00Z")
            if ip == "127.0.0.12":
                raise DeviceCommunicationError("Unreachable")
            raise RuntimeError("Unexpected bug on AP-3")

        grpc_client.echo.side_effect = echo_side_effect

        monitor = HealthMonitorService(
            device_repository=device_repo,
            configuration_service=config_service,
            grpc_client=grpc_client,
            interval_seconds=60.0,
            failure_threshold=2,
        )

        # Cycle 1: AP-1 ONLINE, AP-2 fail=1 (UNKNOWN), AP-3 unexpected exception fail=1 (UNKNOWN)
        asyncio.run(monitor.run_cycle())
        assert device_repo.get_health_status(d1.device.id) == HEALTH_STATUS_ONLINE
        assert monitor.get_failure_count(d1.device.id) == 0
        assert device_repo.get_health_status(d2.device.id) == HEALTH_STATUS_UNKNOWN
        assert monitor.get_failure_count(d2.device.id) == 1
        assert device_repo.get_health_status(d3.device.id) == HEALTH_STATUS_UNKNOWN
        assert monitor.get_failure_count(d3.device.id) == 1

        # Cycle 2: AP-1 stays ONLINE; AP-2 and AP-3 reach threshold -> OFFLINE
        asyncio.run(monitor.run_cycle())
        assert device_repo.get_health_status(d1.device.id) == HEALTH_STATUS_ONLINE
        assert device_repo.get_health_status(d2.device.id) == HEALTH_STATUS_OFFLINE
        assert device_repo.get_health_status(d3.device.id) == HEALTH_STATUS_OFFLINE
    finally:
        db.close()


def test_history_retention_follows_device_deletion_policy(tmp_path):
    db, device_repo, _config_repo, grpc_client, config_service = _setup_controller(tmp_path)
    try:
        dev = device_repo.create_device_with_initial_state(
            device_id="AP-HIST", management_ip="127.0.0.19"
        )
        monitor = HealthMonitorService(
            device_repository=device_repo,
            configuration_service=config_service,
            grpc_client=grpc_client,
            interval_seconds=60.0,
            failure_threshold=2,
        )
        grpc_client.echo.return_value = RemoteEchoResult(
            "r", "AP-HIST", True, "2026-12-16T10:00:00Z"
        )
        asyncio.run(monitor.run_cycle())
        assert len(device_repo.get_status_history(dev.device.id)) == 2

        assert device_repo.delete_device(dev.device.id) is True
        assert device_repo.get_status_history(dev.device.id) == []
    finally:
        db.close()


def test_auto_resync_skips_in_sync_retries_failed_and_rejects_version_mismatch(tmp_path):
    db, device_repo, config_repo, grpc_client, config_service = _setup_controller(tmp_path)
    try:
        dev = device_repo.create_device_with_initial_state(
            device_id="AP-SYNC", management_ip="127.0.0.20"
        )
        rec_id = dev.device.id
        monitor = HealthMonitorService(
            device_repository=device_repo,
            configuration_service=config_service,
            grpc_client=grpc_client,
            interval_seconds=60.0,
            failure_threshold=2,
        )

        # Save desired v1 and mark OUT_OF_SYNC
        config_repo.save_desired_configuration_pending(
            device_record_id=rec_id,
            device_name="AP-Sync-Name",
            mac_address="AA:BB:CC:DD:EE:01",
            ssid="Corp-WiFi",
            vlan_id=100,
            location="HQ",
            device_type="AP",
            config_version=1,
        )
        config_repo.mark_out_of_sync(rec_id, error_message="Initial push failed")

        # 1. Echo succeeds, but ApplyConfiguration returns mismatched applied_version=0 -> stays OUT_OF_SYNC
        grpc_client.echo.return_value = RemoteEchoResult(
            "r1", "AP-SYNC", True, "2026-12-16T10:00:00Z"
        )
        grpc_client.apply_configuration.return_value = RemoteApplyResult(
            success=True, applied_version=0, message="Stale ack"
        )
        asyncio.run(monitor.run_cycle())
        detail = device_repo.get_device_detail(rec_id)
        assert detail.health_status == HEALTH_STATUS_ONLINE
        assert detail.sync_state.sync_status == SYNC_STATUS_OUT_OF_SYNC
        assert detail.configuration.config_version == 1

        # 2. Next cycle: ApplyConfiguration raises comm error -> stays OUT_OF_SYNC, config retained
        grpc_client.apply_configuration.side_effect = DeviceCommunicationError("Transient drop")
        asyncio.run(monitor.run_cycle())
        detail = device_repo.get_device_detail(rec_id)
        assert detail.sync_state.sync_status == SYNC_STATUS_OUT_OF_SYNC
        assert detail.configuration.ssid == "Corp-WiFi"

        # 3. Next cycle: ApplyConfiguration succeeds with matching version=1 -> IN_SYNC
        grpc_client.apply_configuration.side_effect = None
        grpc_client.apply_configuration.return_value = RemoteApplyResult(
            success=True, applied_version=1, message="Applied v1"
        )
        asyncio.run(monitor.run_cycle())
        detail = device_repo.get_device_detail(rec_id)
        assert detail.sync_state.sync_status == SYNC_STATUS_IN_SYNC
        assert detail.sync_state.last_error is None

        # 4. Subsequent cycle while IN_SYNC must NOT call apply_configuration again
        grpc_client.apply_configuration.reset_mock()
        asyncio.run(monitor.run_cycle())
        assert grpc_client.apply_configuration.call_count == 0
    finally:
        db.close()


def test_concurrent_resync_does_not_trigger_duplicate_pushes(tmp_path):
    db, device_repo, config_repo, grpc_client, config_service = _setup_controller(tmp_path)
    try:
        dev = device_repo.create_device_with_initial_state(
            device_id="AP-CONC", management_ip="127.0.0.25"
        )
        rec_id = dev.device.id
        config_repo.save_desired_configuration_pending(
            device_record_id=rec_id,
            device_name="AP-Conc",
            mac_address=None,
            ssid="Conc-WiFi",
            vlan_id=50,
            location=None,
            device_type=None,
            config_version=1,
        )
        config_repo.mark_out_of_sync(rec_id, error_message="Offline earlier")

        entered = threading.Event()
        release = threading.Event()
        calls = 0

        def slow_apply(_ip, _cfg):
            nonlocal calls
            calls += 1
            entered.set()
            release.wait(timeout=2.0)
            return RemoteApplyResult(success=True, applied_version=1, message="Applied")

        grpc_client.apply_configuration.side_effect = slow_apply

        async def run_concurrent():
            t1 = asyncio.create_task(asyncio.to_thread(config_service.resynchronize_device, rec_id))
            await asyncio.to_thread(entered.wait, 2.0)
            # Second concurrent call must skip without calling apply_configuration
            res2 = await asyncio.to_thread(config_service.resynchronize_device, rec_id)
            release.set()
            res1 = await t1
            return res1, res2

        res1, res2 = asyncio.run(run_concurrent())
        assert calls == 1
        assert res1 is not None and res1.applied is True
        assert res2 is None
    finally:
        db.close()


def test_single_monitoring_loop_on_duplicate_start_and_graceful_stop(tmp_path):
    db, device_repo, _config_repo, grpc_client, config_service = _setup_controller(tmp_path)
    try:
        monitor = HealthMonitorService(
            device_repository=device_repo,
            configuration_service=config_service,
            grpc_client=grpc_client,
            interval_seconds=60.0,
            failure_threshold=2,
        )

        async def verify_lifecycle():
            await monitor.start()
            first_task = monitor._task
            assert monitor.is_running is True
            await monitor.start()
            assert monitor._task is first_task
            await monitor.stop()
            assert monitor.is_running is False
            assert monitor._task is None

        asyncio.run(verify_lifecycle())
    finally:
        db.close()
