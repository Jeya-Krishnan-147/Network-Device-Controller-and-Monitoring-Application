"""Tests for offline configuration retention, partial-update merging, and recovery sync."""

import asyncio
import socket
import threading
import time
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from controller.app.core.config import ControllerConfig
from controller.app.core.database import ControllerDatabase
from controller.app.core.exceptions import DeviceCommunicationError
from controller.app.grpc.device_client import RemoteApplyResult
from controller.app.main import create_app
from controller.app.models.controller import (
    HEALTH_STATUS_OFFLINE,
    HEALTH_STATUS_ONLINE,
    SYNC_STATUS_IN_SYNC,
    SYNC_STATUS_OUT_OF_SYNC,
)
from controller.app.repositories.configuration_repository import ConfigurationRepository
from controller.app.repositories.device_repository import DeviceRepository
from controller.app.services.configuration_service import ConfigurationService
from device.app.core.config import DeviceConfig
from device.app.grpc_server.server import DeviceGrpcServer
from device.app.models.device import DeviceIdentity
from device.app.repositories.sqlite_repository import SQLiteDeviceRepository
from device.app.services.device_service import DeviceService as SimDeviceService


def _start_sim_device(db_path, device_id="DEV-OFFLINE-01", management_ip="127.0.0.1", port=0):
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


def _wait_until(predicate, timeout: float = 6.0, interval: float = 0.05):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(interval)
    raise AssertionError("Condition was not met before timeout.")


def _reserve_unused_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_single_update_while_offline_retains_config_and_returns_200_nonblocking(tmp_path):
    dev_db = tmp_path / "sim_single.db"
    repo, server, port = _start_sim_device(dev_db, device_id="DEV-OFF-1")

    ctrl_cfg = ControllerConfig(
        database_path=tmp_path / "ctrl_single.db",
        grpc_timeout_seconds=1.0,
        device_grpc_port=port,
        health_check_interval_seconds=0.1,
        health_check_failure_threshold=2,
    )

    try:
        with TestClient(create_app(ctrl_cfg)) as client:
            rec_id = client.post(
                "/api/devices", json={"management_ip": "127.0.0.1"}
            ).json()["id"]

            _wait_until(
                lambda: client.get(f"/api/devices/{rec_id}").json()["health_status"]
                == HEALTH_STATUS_ONLINE
            )

            # Take device offline and wait for OFFLINE detection
            server.stop(grace=1.0)
            repo.close()
            _wait_until(
                lambda: client.get(f"/api/devices/{rec_id}").json()["health_status"]
                == HEALTH_STATUS_OFFLINE
            )

            # Submit update while OFFLINE -> succeeds immediately (non-blocking) with OUT_OF_SYNC
            start_t = time.monotonic()
            resp = client.put(
                f"/api/devices/{rec_id}/config",
                json={"device_name": "AP-Offline-1"},
            )
            elapsed = time.monotonic() - start_t
            assert elapsed < 0.5
            assert resp.status_code == 200
            body = resp.json()
            assert body["applied"] is False
            assert body["sync_status"] == SYNC_STATUS_OUT_OF_SYNC
            assert body["config_version"] == 1
            assert body["configuration"]["device_name"] == "AP-Offline-1"

            stored = client.get(f"/api/devices/{rec_id}/config").json()
            assert stored["sync_status"] == SYNC_STATUS_OUT_OF_SYNC
            assert stored["controller_configuration"]["device_name"] == "AP-Offline-1"
            assert stored["controller_configuration"]["config_version"] == 1
            assert stored["device_configuration"] is None
            assert stored["device_reachable"] is False
    finally:
        server.stop(grace=1.0)
        repo.close()


def test_multiple_partial_updates_while_offline_merge_and_preserve_all_fields(tmp_path):
    ctrl_cfg = ControllerConfig(
        database_path=tmp_path / "ctrl_merge.db",
        grpc_timeout_seconds=1.0,
        device_grpc_port=_reserve_unused_port(),
        health_check_interval_seconds=60.0,
        health_check_failure_threshold=2,
    )

    with TestClient(create_app(ctrl_cfg)) as client:
        device_repo = client.app.state.device_service._device_repo
        config_repo = ConfigurationRepository(client.app.state.database)

        # Register device directly and give it an existing baseline config (v0 -> baseline or v1)
        created = device_repo.create_device_with_initial_state(
            device_id="DEV-MERGE-01",
            management_ip="127.0.0.44",
        )
        rec_id = created.device.id
        device_repo.record_health_status_transition(
            rec_id, HEALTH_STATUS_OFFLINE, "Simulated offline for test"
        )

        # Case A: Starting from NULL (v0) -> v1 (EX-1) -> v2 (East) -> v3 (West)
        r1 = client.put(f"/api/devices/{rec_id}/config", json={"device_name": "EX-1"})
        assert r1.status_code == 200
        assert r1.json()["config_version"] == 1
        assert r1.json()["sync_status"] == SYNC_STATUS_OUT_OF_SYNC

        r2 = client.put(f"/api/devices/{rec_id}/config", json={"location": "East"})
        assert r2.status_code == 200
        assert r2.json()["config_version"] == 2
        assert r2.json()["configuration"]["device_name"] == "EX-1"
        assert r2.json()["configuration"]["location"] == "East"

        r3 = client.put(f"/api/devices/{rec_id}/config", json={"location": "West"})
        assert r3.status_code == 200
        assert r3.json()["config_version"] == 3
        assert r3.json()["sync_status"] == SYNC_STATUS_OUT_OF_SYNC
        assert r3.json()["configuration"]["device_name"] == "EX-1"
        assert r3.json()["configuration"]["location"] == "West"

        # Case B: Second device with pre-existing MAC, VLAN, SSID before going OFFLINE
        created2 = device_repo.create_device_with_initial_state(
            device_id="DEV-MERGE-02",
            management_ip="127.0.0.45",
        )
        rec_id2 = created2.device.id
        config_repo.save_desired_configuration_pending(
            device_record_id=rec_id2,
            device_name="ORIG-NAME",
            mac_address="AA:BB:CC:DD:EE:99",
            ssid="Corp-WLAN",
            vlan_id=300,
            location="Lobby",
            device_type="AP",
            config_version=1,
        )
        config_repo.mark_in_sync(rec_id2, expected_version=1)
        device_repo.record_health_status_transition(
            rec_id2, HEALTH_STATUS_OFFLINE, "Simulated offline"
        )

        # Partial updates while offline must preserve MAC, VLAN, SSID, device_type, and IP
        client.put(f"/api/devices/{rec_id2}/config", json={"device_name": "EX-1"})
        client.put(f"/api/devices/{rec_id2}/config", json={"location": "East"})
        final_resp = client.put(f"/api/devices/{rec_id2}/config", json={"location": "West"})
        assert final_resp.status_code == 200

        cfg = final_resp.json()["configuration"]
        assert cfg["device_name"] == "EX-1"
        assert cfg["location"] == "West"
        assert cfg["mac_address"] == "AA:BB:CC:DD:EE:99"
        assert cfg["vlan_id"] == 300
        assert cfg["ssid"] == "Corp-WLAN"
        assert cfg["device_type"] == "AP"
        assert cfg["config_version"] == 4
        assert final_resp.json()["sync_status"] == SYNC_STATUS_OUT_OF_SYNC
        assert client.get(f"/api/devices/{rec_id2}").json()["management_ip"] == "127.0.0.45"


def test_end_to_end_offline_updates_recovery_and_auto_resync_real_device(tmp_path):
    dev_db = tmp_path / "sim_e2e.db"
    repo, server, port = _start_sim_device(dev_db, device_id="DEV-E2E-SYNC")

    ctrl_cfg = ControllerConfig(
        database_path=tmp_path / "ctrl_e2e.db",
        grpc_timeout_seconds=1.0,
        device_grpc_port=port,
        health_check_interval_seconds=0.1,
        health_check_failure_threshold=2,
    )

    try:
        with TestClient(create_app(ctrl_cfg)) as client:
            # 1. Register & push initial baseline configuration (MAC, VLAN, SSID) while ONLINE
            reg = client.post("/api/devices", json={"management_ip": "127.0.0.1"})
            assert reg.status_code == 201
            rec_id = reg.json()["id"]

            _wait_until(
                lambda: client.get(f"/api/devices/{rec_id}").json()["health_status"]
                == HEALTH_STATUS_ONLINE
            )

            base_upd = client.put(
                f"/api/devices/{rec_id}/config",
                json={
                    "device_name": "INIT-AP",
                    "mac_address": "11:22:33:44:55:66",
                    "ssid": "Main-SSID",
                    "vlan_id": 100,
                    "location": "Initial",
                },
            )
            assert base_upd.status_code == 200
            assert base_upd.json()["sync_status"] == SYNC_STATUS_IN_SYNC
            assert base_upd.json()["config_version"] == 1

            # 2. Stop device -> wait for controller to mark OFFLINE
            server.stop(grace=1.0)
            repo.close()
            _wait_until(
                lambda: client.get(f"/api/devices/{rec_id}").json()["health_status"]
                == HEALTH_STATUS_OFFLINE
            )

            # 3. Perform multiple partial updates while OFFLINE (v2, v3, v4)
            u2 = client.put(f"/api/devices/{rec_id}/config", json={"device_name": "EX-1"})
            u3 = client.put(f"/api/devices/{rec_id}/config", json={"location": "East"})
            u4 = client.put(f"/api/devices/{rec_id}/config", json={"location": "West"})
            assert u2.status_code == 200 and u2.json()["config_version"] == 2
            assert u3.status_code == 200 and u3.json()["config_version"] == 3
            assert u4.status_code == 200 and u4.json()["config_version"] == 4
            assert u4.json()["sync_status"] == SYNC_STATUS_OUT_OF_SYNC

            # 4. Restart device -> wait for Echo recovery -> automatic push of complete v4 -> IN_SYNC
            repo2, server2, _ = _start_sim_device(dev_db, device_id="DEV-E2E-SYNC", port=port)
            try:
                _wait_until(
                    lambda: (
                        client.get(f"/api/devices/{rec_id}").json()["health_status"]
                        == HEALTH_STATUS_ONLINE
                        and client.get(f"/api/devices/{rec_id}").json()["sync_state"][
                            "sync_status"
                        ]
                        == SYNC_STATUS_IN_SYNC
                    ),
                    timeout=6.0,
                )

                # Confirm device SQLite persisted the complete merged configuration at v4
                applied = repo2.get_applied_configuration()
                assert applied.config_version == 4
                assert applied.device_name == "EX-1"
                assert applied.location == "West"
                assert applied.mac_address == "11:22:33:44:55:66"
                assert applied.ssid == "Main-SSID"
                assert applied.vlan_id == 100
            finally:
                server2.stop(grace=1.0)
                repo2.close()
    finally:
        server.stop(grace=1.0)
        repo.close()


def test_offline_updates_survive_controller_restart_and_sync_after_device_recovers(tmp_path):
    dev_db = tmp_path / "sim_restart.db"
    ctrl_db = tmp_path / "ctrl_restart.db"
    repo, server, port = _start_sim_device(dev_db, device_id="DEV-RESTART-01")

    ctrl_cfg = ControllerConfig(
        database_path=ctrl_db,
        grpc_timeout_seconds=1.0,
        device_grpc_port=port,
        health_check_interval_seconds=0.1,
        health_check_failure_threshold=2,
    )

    try:
        # Phase A: Register, go offline, submit multiple partial updates, then stop controller
        with TestClient(create_app(ctrl_cfg)) as client1:
            rec_id = client1.post(
                "/api/devices", json={"management_ip": "127.0.0.1"}
            ).json()["id"]

            _wait_until(
                lambda: client1.get(f"/api/devices/{rec_id}").json()["health_status"]
                == HEALTH_STATUS_ONLINE
            )

            client1.put(
                f"/api/devices/{rec_id}/config",
                json={"mac_address": "AA:11:BB:22:CC:33", "vlan_id": 88},
            )

            server.stop(grace=1.0)
            repo.close()
            _wait_until(
                lambda: client1.get(f"/api/devices/{rec_id}").json()["health_status"]
                == HEALTH_STATUS_OFFLINE
            )

            client1.put(f"/api/devices/{rec_id}/config", json={"device_name": "EX-1"})
            client1.put(f"/api/devices/{rec_id}/config", json={"location": "East"})
            client1.put(f"/api/devices/{rec_id}/config", json={"location": "West"})

        # Phase B: Controller restarts against the same SQLite DB while device is still offline
        with TestClient(create_app(ctrl_cfg)) as client2:
            retained = client2.get(f"/api/devices/{rec_id}/config").json()
            assert retained["sync_status"] == SYNC_STATUS_OUT_OF_SYNC
            assert retained["controller_configuration"]["config_version"] == 4
            assert retained["controller_configuration"]["device_name"] == "EX-1"
            assert retained["controller_configuration"]["location"] == "West"
            assert retained["controller_configuration"]["mac_address"] == "AA:11:BB:22:CC:33"
            assert retained["controller_configuration"]["vlan_id"] == 88
            assert retained["device_configuration"] is None
            assert retained["device_reachable"] is False

            # Phase C: Bring device back online -> restarted controller auto-syncs v4
            repo2, server2, _ = _start_sim_device(dev_db, device_id="DEV-RESTART-01", port=port)
            try:
                _wait_until(
                    lambda: (
                        client2.get(f"/api/devices/{rec_id}").json()["health_status"]
                        == HEALTH_STATUS_ONLINE
                        and client2.get(f"/api/devices/{rec_id}").json()["sync_state"][
                            "sync_status"
                        ]
                        == SYNC_STATUS_IN_SYNC
                    ),
                    timeout=6.0,
                )
                applied = repo2.get_applied_configuration()
                assert applied.config_version == 4
                assert applied.device_name == "EX-1"
                assert applied.location == "West"
                assert applied.mac_address == "AA:11:BB:22:CC:33"
                assert applied.vlan_id == 88
            finally:
                server2.stop(grace=1.0)
                repo2.close()
    finally:
        server.stop(grace=1.0)
        repo.close()


def test_stale_acknowledgment_cannot_mark_newer_desired_version_in_sync(tmp_path):
    db = ControllerDatabase(tmp_path / "stale_ack.db")
    db.initialize()
    try:
        device_repo = DeviceRepository(db)
        config_repo = ConfigurationRepository(db)
        grpc_client = MagicMock()
        config_service = ConfigurationService(device_repo, config_repo, grpc_client)

        dev = device_repo.create_device_with_initial_state(
            device_id="DEV-STALE-ACK",
            management_ip="127.0.0.77",
        )
        rec_id = dev.device.id

        # Controller stores v2 then v3
        config_repo.save_desired_configuration_pending(
            device_record_id=rec_id,
            device_name="EX-1",
            mac_address=None,
            ssid=None,
            vlan_id=None,
            location="East",
            device_type=None,
            config_version=2,
        )
        config_repo.save_desired_configuration_pending(
            device_record_id=rec_id,
            device_name="EX-1",
            mac_address=None,
            ssid=None,
            vlan_id=None,
            location="West",
            device_type=None,
            config_version=3,
        )

        # Direct stale ack for version 2 must NOT mark v3 as IN_SYNC
        stale_sync = config_repo.mark_in_sync(rec_id, expected_version=2)
        assert stale_sync.sync_status == SYNC_STATUS_OUT_OF_SYNC
        assert "stale acknowledgment" in (stale_sync.last_error or "").lower()

        # Device returning applied_version=2 when controller pushed v3 must stay OUT_OF_SYNC
        grpc_client.apply_configuration.return_value = RemoteApplyResult(
            success=True, applied_version=2, message="Applied v2 only"
        )
        outcome = config_service.resynchronize_device(rec_id)
        assert outcome is not None
        assert outcome.applied is False
        assert outcome.sync_state.sync_status == SYNC_STATUS_OUT_OF_SYNC

        # Device returning matching applied_version=3 marks IN_SYNC
        grpc_client.apply_configuration.return_value = RemoteApplyResult(
            success=True, applied_version=3, message="Applied v3"
        )
        outcome2 = config_service.resynchronize_device(rec_id)
        assert outcome2 is not None
        assert outcome2.applied is True
        assert outcome2.sync_state.sync_status == SYNC_STATUS_IN_SYNC
    finally:
        db.close()


def test_sync_failure_retains_desired_config_and_subsequent_retry_succeeds(tmp_path):
    db = ControllerDatabase(tmp_path / "retry.db")
    db.initialize()
    try:
        device_repo = DeviceRepository(db)
        config_repo = ConfigurationRepository(db)
        grpc_client = MagicMock()
        config_service = ConfigurationService(device_repo, config_repo, grpc_client)

        dev = device_repo.create_device_with_initial_state(
            device_id="DEV-RETRY",
            management_ip="127.0.0.88",
        )
        rec_id = dev.device.id
        config_repo.save_desired_configuration_pending(
            device_record_id=rec_id,
            device_name="EX-1",
            mac_address="AA:BB:CC:DD:EE:00",
            ssid="WLAN-Retry",
            vlan_id=10,
            location="West",
            device_type=None,
            config_version=3,
        )
        config_repo.mark_out_of_sync(rec_id, error_message="Offline")

        # First resync fails with gRPC error -> desired config retained, OUT_OF_SYNC
        grpc_client.apply_configuration.side_effect = DeviceCommunicationError("gRPC error")
        fail_res = config_service.resynchronize_device(rec_id)
        assert fail_res is not None
        assert fail_res.applied is False
        assert fail_res.sync_state.sync_status == SYNC_STATUS_OUT_OF_SYNC
        detail = device_repo.get_device_detail(rec_id)
        assert detail.configuration.device_name == "EX-1"
        assert detail.configuration.location == "West"
        assert detail.configuration.config_version == 3

        # Subsequent retry succeeds -> IN_SYNC
        grpc_client.apply_configuration.side_effect = None
        grpc_client.apply_configuration.return_value = RemoteApplyResult(
            success=True, applied_version=3, message="OK"
        )
        ok_res = config_service.resynchronize_device(rec_id)
        assert ok_res is not None
        assert ok_res.applied is True
        assert ok_res.sync_state.sync_status == SYNC_STATUS_IN_SYNC
    finally:
        db.close()
