"""Tests for dual controller/device config GET API, sync statuses, CORS, and env defaults."""

from pathlib import Path
import socket
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest

from controller.app.core.config import ControllerConfig
from controller.app.core.exceptions import ControllerConfigError, DeviceCommunicationError
from controller.app.main import create_app
from controller.app.models.controller import (
    HEALTH_STATUS_OFFLINE,
    SYNC_STATUS_IN_SYNC,
    SYNC_STATUS_OUT_OF_SYNC,
    SYNC_STATUS_PENDING,
)
from controller.app.repositories.configuration_repository import ConfigurationRepository
from device.app.core.config import DeviceConfig
from device.app.grpc_server.server import DeviceGrpcServer
from device.app.models.device import DeviceIdentity
from device.app.repositories.sqlite_repository import SQLiteDeviceRepository
from device.app.services.device_service import DeviceService as SimDeviceService


def _start_sim_device(db_path, device_id="DEV-CMP-01", management_ip="127.0.0.1", port=0):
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


def _reserve_unused_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_get_config_returns_both_controller_and_live_device_configurations(tmp_path):
    dev_db = tmp_path / "sim_cmp.db"
    repo, server, port = _start_sim_device(dev_db, device_id="DEVICE_001")

    ctrl_cfg = ControllerConfig(
        database_path=tmp_path / "ctrl_cmp.db",
        grpc_timeout_seconds=2.0,
        device_grpc_port=port,
        health_check_interval_seconds=60.0,
        health_check_failure_threshold=2,
    )

    try:
        with TestClient(create_app(ctrl_cfg)) as client:
            rec_id = client.post(
                "/api/devices", json={"management_ip": "127.0.0.1"}
            ).json()["id"]

            # Push v1 so device has applied v1 (Old-WiFi / East)
            v1 = client.put(
                f"/api/devices/{rec_id}/config",
                json={
                    "device_name": "EX-1",
                    "mac_address": "AA:BB:CC:DD:EE:FF",
                    "ssid": "Old-WiFi",
                    "vlan_id": 100,
                    "location": "East",
                    "device_type": "AP",
                },
            )
            assert v1.status_code == 200
            assert v1.json()["sync_status"] == SYNC_STATUS_IN_SYNC

            # Create divergence: update controller desired v2 while keeping device at v1
            config_repo = ConfigurationRepository(client.app.state.database)
            config_repo.save_desired_configuration_pending(
                device_record_id=rec_id,
                device_name="EX-1",
                mac_address="AA:BB:CC:DD:EE:FF",
                ssid="New-WiFi",
                vlan_id=100,
                location="West",
                device_type="AP",
                config_version=2,
            )
            config_repo.mark_out_of_sync(rec_id, error_message="Pending push")

            resp = client.get(f"/api/devices/{rec_id}/config")
            assert resp.status_code == 200
            body = resp.json()
            assert body["device_record_id"] == rec_id
            assert body["device_id"] == "DEVICE_001"
            assert body["device_reachable"] is True
            assert body["sync_status"] == SYNC_STATUS_OUT_OF_SYNC

            assert body["controller_configuration"]["ssid"] == "New-WiFi"
            assert body["controller_configuration"]["location"] == "West"
            assert body["controller_configuration"]["config_version"] == 2

            assert body["device_configuration"]["ssid"] == "Old-WiFi"
            assert body["device_configuration"]["location"] == "East"
            assert body["device_configuration"]["config_version"] == 1

            # Verify reading live device config never overwrote controller desired state
            after = client.get(f"/api/devices/{rec_id}").json()
            assert after["desired_configuration"]["ssid"] == "New-WiFi"
            assert after["desired_configuration"]["config_version"] == 2
    finally:
        server.stop(grace=1.0)
        repo.close()


def test_get_config_handles_unreachable_device_gracefully(tmp_path):
    dev_db = tmp_path / "sim_unreach.db"
    repo, server, port = _start_sim_device(dev_db, device_id="DEVICE_UNREACH")

    ctrl_cfg = ControllerConfig(
        database_path=tmp_path / "ctrl_unreach.db",
        grpc_timeout_seconds=1.0,
        device_grpc_port=port,
        health_check_interval_seconds=60.0,
        health_check_failure_threshold=2,
    )

    try:
        with TestClient(create_app(ctrl_cfg)) as client:
            rec_id = client.post(
                "/api/devices", json={"management_ip": "127.0.0.1"}
            ).json()["id"]

            # Mark device OFFLINE and store desired configuration
            device_repo = client.app.state.device_service._device_repo
            device_repo.record_health_status_transition(
                rec_id, HEALTH_STATUS_OFFLINE, "Simulated offline"
            )
            client.put(
                f"/api/devices/{rec_id}/config",
                json={"device_name": "Offline-AP", "ssid": "Desired-SSID", "vlan_id": 20},
            )

            # Stop device so GetConfiguration fails
            server.stop(grace=1.0)
            repo.close()

            resp = client.get(f"/api/devices/{rec_id}/config")
            assert resp.status_code == 200
            body = resp.json()
            assert body["device_reachable"] is False
            assert body["device_configuration"] is None
            assert body["controller_configuration"]["device_name"] == "Offline-AP"
            assert body["controller_configuration"]["ssid"] == "Desired-SSID"
            assert body["controller_configuration"]["config_version"] == 1
            assert body["sync_status"] == SYNC_STATUS_OUT_OF_SYNC

            # Even unexpected gRPC failure must not fail the GET /config endpoint
            with patch.object(
                client.app.state.configuration_service._grpc_client,
                "get_configuration",
                side_effect=DeviceCommunicationError("Simulated gRPC error"),
            ):
                resp2 = client.get(f"/api/devices/{rec_id}/config")
                assert resp2.status_code == 200
                assert resp2.json()["device_reachable"] is False
                assert resp2.json()["device_configuration"] is None
    finally:
        server.stop(grace=1.0)
        repo.close()


def test_sync_statuses_remain_pending_in_sync_out_of_sync_only(tmp_path):
    dev_db = tmp_path / "sim_sync.db"
    repo, server, port = _start_sim_device(dev_db, device_id="DEV-SYNC-STATES")

    ctrl_cfg = ControllerConfig(
        database_path=tmp_path / "ctrl_sync.db",
        grpc_timeout_seconds=1.0,
        device_grpc_port=port,
        health_check_interval_seconds=60.0,
        health_check_failure_threshold=2,
    )

    try:
        with TestClient(create_app(ctrl_cfg)) as client:
            reg = client.post("/api/devices", json={"management_ip": "127.0.0.1"}).json()
            rec_id = reg["id"]
            assert reg["sync_state"]["sync_status"] == SYNC_STATUS_IN_SYNC
            assert client.get("/api/summary").json()["in_sync_devices"] == 1

            in_sync = client.put(
                f"/api/devices/{rec_id}/config",
                json={"ssid": "Corp"},
            ).json()
            assert in_sync["sync_status"] == SYNC_STATUS_IN_SYNC
            assert client.get("/api/summary").json()["in_sync_devices"] == 1

            # Mark offline and push update -> sync_status must be OUT_OF_SYNC (not DEVICE_UNREACHABLE)
            client.app.state.device_service._device_repo.record_health_status_transition(
                rec_id, HEALTH_STATUS_OFFLINE, "Offline"
            )
            out_sync = client.put(
                f"/api/devices/{rec_id}/config",
                json={"ssid": "Corp-2"},
            ).json()
            assert out_sync["sync_status"] == SYNC_STATUS_OUT_OF_SYNC

            dev_detail = client.get(f"/api/devices/{rec_id}").json()
            assert dev_detail["health_status"] == HEALTH_STATUS_OFFLINE
            assert dev_detail["sync_state"]["sync_status"] == SYNC_STATUS_OUT_OF_SYNC
            summary = client.get("/api/summary").json()
            assert summary["offline_devices"] == 1
            assert summary["out_of_sync_devices"] == 1
    finally:
        server.stop(grace=1.0)
        repo.close()


def test_cors_middleware_allows_configured_comma_separated_origins_and_blocks_others(tmp_path):
    cfg = ControllerConfig.from_env(
        {
            "CONTROLLER_DATABASE_PATH": str(tmp_path / "cors.db"),
            "DEVICE_GRPC_PORT": str(_reserve_unused_port()),
            "CORS_ORIGINS": " http://localhost:5173 , http://127.0.0.1:3000 ",
        }
    )
    assert cfg.cors_origins == ("http://localhost:5173", "http://127.0.0.1:3000")

    with TestClient(create_app(cfg)) as client:
        for allowed in ("http://localhost:5173", "http://127.0.0.1:3000"):
            resp = client.get("/healthz", headers={"Origin": allowed})
            assert resp.status_code == 200
            assert resp.headers.get("access-control-allow-origin") == allowed

            preflight = client.options(
                "/api/devices",
                headers={
                    "Origin": allowed,
                    "Access-Control-Request-Method": "PUT",
                    "Access-Control-Request-Headers": "Content-Type",
                },
            )
            assert preflight.status_code == 200
            assert preflight.headers.get("access-control-allow-origin") == allowed

        blocked = client.get("/healthz", headers={"Origin": "http://evil.example.com"})
        assert blocked.status_code == 200
        assert "access-control-allow-origin" not in blocked.headers


def test_cors_rejects_wildcard_origin(tmp_path):
    with pytest.raises(ControllerConfigError, match="Wildcard"):
        ControllerConfig.from_env(
            {
                "CONTROLLER_DATABASE_PATH": str(tmp_path / "cors_wild.db"),
                "CORS_ORIGINS": "*",
            }
        )


def test_env_defaults_and_env_example_consistency(tmp_path):
    default_cfg = ControllerConfig.from_env(
        {"CONTROLLER_DATABASE_PATH": str(tmp_path / "defaults.db")}
    )
    assert default_cfg.health_check_interval_seconds == 60.0
    assert default_cfg.health_check_failure_threshold == 2
    assert default_cfg.grpc_timeout_seconds == 5.0
    assert default_cfg.cors_origins == ()

    custom_cfg = ControllerConfig.from_env(
        {
            "CONTROLLER_DATABASE_PATH": str(tmp_path / "custom.db"),
            "HEALTH_CHECK_INTERVAL_SECONDS": "30",
            "HEALTH_CHECK_FAILURE_THRESHOLD": "4",
            "GRPC_TIMEOUT_SECONDS": "7",
            "CORS_ORIGINS": "http://localhost:5173",
        }
    )
    assert custom_cfg.health_check_interval_seconds == 30.0
    assert custom_cfg.health_check_failure_threshold == 4
    assert custom_cfg.grpc_timeout_seconds == 7.0
    assert custom_cfg.cors_origins == ("http://localhost:5173",)

    env_example = (Path(__file__).resolve().parents[2] / ".env.example").read_text()
    assert "HEALTH_CHECK_INTERVAL_SECONDS=60" in env_example
    assert "HEALTH_CHECK_FAILURE_THRESHOLD=2" in env_example
    assert "GRPC_TIMEOUT_SECONDS=5" in env_example
    assert "CORS_ORIGINS=" in env_example
