"""Tests for device health status transition history persistence and REST API."""

import asyncio
from datetime import datetime
import sqlite3
import time
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from controller.app.core.config import ControllerConfig
from controller.app.core.database import ControllerDatabase
from controller.app.core.exceptions import DeviceCommunicationError
from controller.app.grpc.device_client import RemoteEchoResult
from controller.app.main import create_app
from controller.app.models.controller import (
    HEALTH_STATUS_OFFLINE,
    HEALTH_STATUS_ONLINE,
    HEALTH_STATUS_UNKNOWN,
)
from controller.app.monitoring.health_monitor import HealthMonitorService
from controller.app.repositories.configuration_repository import ConfigurationRepository
from controller.app.repositories.device_repository import DeviceRepository
from controller.app.services.configuration_service import ConfigurationService
from device.app.core.config import DeviceConfig
from device.app.grpc_server.server import DeviceGrpcServer
from device.app.models.device import DeviceIdentity
from device.app.repositories.sqlite_repository import SQLiteDeviceRepository
from device.app.services.device_service import DeviceService as SimDeviceService


def _start_sim_device(db_path, device_id="DEV-HIST-01", management_ip="127.0.0.1", port=0):
    cfg = DeviceConfig(
        device_id=device_id,
        management_ip=management_ip,
        grpc_port=50051,
        database_path=db_path,
    )
    repo = SQLiteDeviceRepository(db_path)
    repo.initialize(DeviceIdentity(device_id=device_id, management_ip=management_ip))
    service = SimDeviceService(cfg, repo)
    server = DeviceGrpcServer(service, host="127.0.0.1", port=port, max_workers=4)
    bound_port = server.start()
    return repo, server, bound_port


def _wait_until(predicate, timeout: float = 5.0, interval: float = 0.05):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(interval)
    raise AssertionError("Condition was not met before timeout.")


def test_history_endpoint_404_for_missing_device_and_empty_for_new_device(tmp_path):
    dev_db = tmp_path / "sim_dev.db"
    repo, server, port = _start_sim_device(dev_db)

    ctrl_cfg = ControllerConfig(
        database_path=tmp_path / "controller.db",
        grpc_timeout_seconds=2.0,
        device_grpc_port=port,
        health_check_interval_seconds=60.0,
        health_check_failure_threshold=2,
    )

    try:
        with TestClient(create_app(ctrl_cfg)) as client:
            # OpenAPI includes history endpoint
            openapi_paths = client.get("/openapi.json").json()["paths"]
            assert "/api/devices/{device_record_id}/history" in openapi_paths

            # Non-existent device returns HTTP 404
            missing = client.get("/api/devices/9999/history")
            assert missing.status_code == 404

            # Newly registered device with no status transitions returns empty history list
            reg = client.post("/api/devices", json={"management_ip": "127.0.0.1"})
            assert reg.status_code == 201
            rec_id = reg.json()["id"]

            hist_resp = client.get(f"/api/devices/{rec_id}/history")
            assert hist_resp.status_code == 200
            body = hist_resp.json()
            assert body["device_record_id"] == rec_id
            assert body["device_id"] == "DEV-HIST-01"
            assert body["history"] == []
    finally:
        server.stop(grace=1.0)
        repo.close()


def test_history_records_transitions_newest_first_and_skips_duplicates(tmp_path):
    ctrl_cfg = ControllerConfig(
        database_path=tmp_path / "controller_hist.db",
        grpc_timeout_seconds=2.0,
        device_grpc_port=50051,
        health_check_interval_seconds=60.0,
        health_check_failure_threshold=2,
    )

    with TestClient(create_app(ctrl_cfg)) as client:
        device_repo = client.app.state.device_service._device_repo
        created = device_repo.create_device_with_initial_state(
            device_id="AP-HIST-01",
            management_ip="127.0.0.50",
        )
        rec_id = created.device.id

        grpc_client = MagicMock()
        grpc_client.timeout_seconds = 2.0
        config_repo = ConfigurationRepository(client.app.state.database)
        config_service = ConfigurationService(device_repo, config_repo, grpc_client)
        monitor = HealthMonitorService(
            device_repository=device_repo,
            configuration_service=config_service,
            grpc_client=grpc_client,
            interval_seconds=60.0,
            failure_threshold=2,
        )

        # Repeated ONLINE checks -> only 1 transition (UNKNOWN -> ONLINE)
        grpc_client.echo.return_value = RemoteEchoResult(
            "r1", "AP-HIST-01", True, "2026-12-16T10:00:00Z"
        )
        asyncio.run(monitor.run_cycle())
        asyncio.run(monitor.run_cycle())

        # 1st failure -> no transition; 2nd failure -> ONLINE -> OFFLINE; 3rd failure -> no duplicate
        grpc_client.echo.side_effect = DeviceCommunicationError("Echo timeout")
        asyncio.run(monitor.run_cycle())
        asyncio.run(monitor.run_cycle())
        asyncio.run(monitor.run_cycle())

        # Recovery -> OFFLINE -> ONLINE; repeat success -> no duplicate
        grpc_client.echo.side_effect = None
        grpc_client.echo.return_value = RemoteEchoResult(
            "r2", "AP-HIST-01", True, "2026-12-16T10:10:00Z"
        )
        asyncio.run(monitor.run_cycle())
        asyncio.run(monitor.run_cycle())

        resp = client.get(f"/api/devices/{rec_id}/history")
        assert resp.status_code == 200
        payload = resp.json()
        assert payload["device_record_id"] == rec_id
        assert payload["device_id"] == "AP-HIST-01"

        history = payload["history"]
        assert len(history) == 3

        # Verify newest-first ordering and exact previous/new status pairs
        assert [(h["previous_status"], h["new_status"]) for h in history] == [
            (HEALTH_STATUS_OFFLINE, HEALTH_STATUS_ONLINE),
            (HEALTH_STATUS_ONLINE, HEALTH_STATUS_OFFLINE),
            (HEALTH_STATUS_UNKNOWN, HEALTH_STATUS_ONLINE),
        ]

        # Verify UTC ISO-8601 timestamps ending with Z
        for item in history:
            assert item["timestamp"].endswith("Z")
            datetime.fromisoformat(item["timestamp"].replace("Z", "+00:00"))

        # Verify SQLite table stores previous_status directly without duplicate Echo rows
        with sqlite3.connect(ctrl_cfg.database_path) as conn:
            rows = conn.execute(
                "SELECT previous_status, status FROM device_status_history WHERE device_record_id = ? ORDER BY id ASC;",
                (rec_id,),
            ).fetchall()
            assert rows == [
                (None, HEALTH_STATUS_UNKNOWN),
                (HEALTH_STATUS_UNKNOWN, HEALTH_STATUS_ONLINE),
                (HEALTH_STATUS_ONLINE, HEALTH_STATUS_OFFLINE),
                (HEALTH_STATUS_OFFLINE, HEALTH_STATUS_ONLINE),
            ]


def test_real_grpc_end_to_end_status_history_endpoint(tmp_path):
    dev_db = tmp_path / "sim_e2e.db"
    repo, server, port = _start_sim_device(dev_db, device_id="DEV-E2E-HIST")

    ctrl_cfg = ControllerConfig(
        database_path=tmp_path / "ctrl_e2e.db",
        grpc_timeout_seconds=1.0,
        device_grpc_port=port,
        health_check_interval_seconds=0.1,
        health_check_failure_threshold=2,
    )

    try:
        with TestClient(create_app(ctrl_cfg)) as client:
            reg = client.post("/api/devices", json={"management_ip": "127.0.0.1"})
            assert reg.status_code == 201
            rec_id = reg.json()["id"]

            # Wait for UNKNOWN -> ONLINE
            _wait_until(
                lambda: client.get(f"/api/devices/{rec_id}").json()["health_status"]
                == HEALTH_STATUS_ONLINE
            )

            # Stop device -> wait for ONLINE -> OFFLINE
            server.stop(grace=1.0)
            repo.close()
            _wait_until(
                lambda: client.get(f"/api/devices/{rec_id}").json()["health_status"]
                == HEALTH_STATUS_OFFLINE
            )

            # Restart device -> wait for OFFLINE -> ONLINE recovery
            repo2, server2, _ = _start_sim_device(
                dev_db, device_id="DEV-E2E-HIST", port=port
            )
            try:
                _wait_until(
                    lambda: client.get(f"/api/devices/{rec_id}").json()["health_status"]
                    == HEALTH_STATUS_ONLINE
                )

                hist = client.get(f"/api/devices/{rec_id}/history")
                assert hist.status_code == 200
                items = hist.json()["history"]
                assert [(i["previous_status"], i["new_status"]) for i in items] == [
                    (HEALTH_STATUS_OFFLINE, HEALTH_STATUS_ONLINE),
                    (HEALTH_STATUS_ONLINE, HEALTH_STATUS_OFFLINE),
                    (HEALTH_STATUS_UNKNOWN, HEALTH_STATUS_ONLINE),
                ]
            finally:
                server2.stop(grace=1.0)
                repo2.close()
    finally:
        server.stop(grace=1.0)
        repo.close()


def test_legacy_database_without_previous_status_column_migrates_cleanly(tmp_path):
    db_path = tmp_path / "legacy.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id TEXT UNIQUE NOT NULL,
                management_ip TEXT UNIQUE NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE device_status_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_record_id INTEGER NOT NULL,
                status TEXT NOT NULL,
                changed_at TEXT NOT NULL,
                reason TEXT NULL
            );
            """
        )
        conn.execute(
            "INSERT INTO devices (id, device_id, management_ip, created_at, updated_at) VALUES (1, 'LEGACY-1', '127.0.0.99', '2026-12-16T09:00:00Z', '2026-12-16T09:00:00Z');"
        )
        conn.execute(
            "INSERT INTO device_status_history (device_record_id, status, changed_at, reason) VALUES (1, 'UNKNOWN', '2026-12-16T09:00:00Z', 'Initial');"
        )
        conn.execute(
            "INSERT INTO device_status_history (device_record_id, status, changed_at, reason) VALUES (1, 'ONLINE', '2026-12-16T09:05:00Z', 'Echo ok');"
        )
        conn.commit()

    db = ControllerDatabase(db_path)
    db.initialize()
    try:
        repo = DeviceRepository(db)
        transitions = repo.get_status_transitions(1)
        assert len(transitions) == 1
        assert transitions[0].previous_status == HEALTH_STATUS_UNKNOWN
        assert transitions[0].status == HEALTH_STATUS_ONLINE
    finally:
        db.close()
