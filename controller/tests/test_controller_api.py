"""End-to-end REST API + real gRPC integration tests for the FastAPI controller."""

import socket
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest

from controller.app.core.config import ControllerConfig
from controller.app.main import create_app
from device.app.core.config import DeviceConfig
from device.app.grpc_server.server import DeviceGrpcServer
from device.app.models.device import DeviceIdentity
from device.app.repositories.sqlite_repository import SQLiteDeviceRepository
from device.app.services.device_service import DeviceService as SimDeviceService


def _reserve_unused_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _start_sim_device(db_path, device_id="DEV-API-01", management_ip="127.0.0.1", port=0):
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


def _make_controller_client(tmp_path, device_port: int):
    ctrl_cfg = ControllerConfig(
        database_path=tmp_path / "controller.db",
        grpc_timeout_seconds=3.0,
        device_grpc_port=device_port,
    )
    app = create_app(ctrl_cfg)
    return TestClient(app)


def test_healthz_and_openapi_endpoints(tmp_path):
    port = _reserve_unused_port()
    with _make_controller_client(tmp_path, port) as client:
        resp = client.get("/healthz")
        assert resp.status_code == 200
        assert resp.json() == {"status": "ok"}

        openapi = client.get("/openapi.json")
        assert openapi.status_code == 200
        paths = openapi.json()["paths"]
        assert "/healthz" in paths
        assert "/api/devices" in paths
        assert "/api/devices/{device_record_id}" in paths
        assert "/api/devices/{device_record_id}/config" in paths
        assert "/api/summary" in paths


def test_onboarding_validation_duplicates_and_no_partial_records(tmp_path):
    repo, server, port = _start_sim_device(
        tmp_path / "dev1.db",
        device_id="DEV-ONBOARD-01",
        management_ip="127.0.0.1",
    )
    try:
        with _make_controller_client(tmp_path, port) as client:
            # 1. Invalid IPv4 rejected with 422
            bad_ip = client.post("/api/devices", json={"management_ip": "invalid-ip"})
            assert bad_ip.status_code == 422

            bad_ipv6 = client.post("/api/devices", json={"management_ip": "::1"})
            assert bad_ipv6.status_code == 422

            # 2. Successful onboarding calls GetDeviceInfo & GetConfiguration, not ApplyConfiguration
            with patch.object(
                client.app.state.device_service._grpc_client,
                "get_configuration",
                wraps=client.app.state.device_service._grpc_client.get_configuration,
            ) as spy_get_cfg, patch.object(
                client.app.state.device_service._grpc_client,
                "apply_configuration",
            ) as spy_apply_cfg:
                reg = client.post("/api/devices", json={"management_ip": "127.0.0.1"})
                assert reg.status_code == 201
                assert spy_get_cfg.call_count == 1
                assert spy_apply_cfg.call_count == 0

            data = reg.json()
            assert data["device_id"] == "DEV-ONBOARD-01"
            assert data["management_ip"] == "127.0.0.1"
            assert data["health_status"] == "UNKNOWN"
            assert data["sync_state"]["sync_status"] == "IN_SYNC"
            assert data["desired_configuration"]["config_version"] == 0
            assert data["desired_configuration"]["ssid"] is None
            assert data["desired_configuration"]["vlan_id"] is None

            # 3. Duplicate management IP rejected with 409
            dup_ip = client.post("/api/devices", json={"management_ip": "127.0.0.1"})
            assert dup_ip.status_code == 409

            # 4. Duplicate device_id (different IP reporting same device_id) rejected with 409
            # Start second simulated device bound on 127.0.0.2 (or mock IP reporting same device_id)
            with patch.object(
                client.app.state.device_service._grpc_client,
                "get_device_info",
                return_value=type(
                    "FakeInfo",
                    (),
                    {"device_id": "DEV-ONBOARD-01", "management_ip": "127.0.0.2"},
                )(),
            ):
                dup_id = client.post("/api/devices", json={"management_ip": "127.0.0.2"})
                assert dup_id.status_code == 409

            # 5. Mismatched management_ip rejected with 502 and leaves no partial DB record
            with patch.object(
                client.app.state.device_service._grpc_client,
                "get_device_info",
                return_value=type(
                    "MismatchInfo",
                    (),
                    {"device_id": "DEV-MISMATCH", "management_ip": "10.0.0.99"},
                )(),
            ):
                mismatch = client.post("/api/devices", json={"management_ip": "127.0.0.3"})
                assert mismatch.status_code == 502

            # 6. Unreachable device rejected with 502 without partial DB record
            unreachable = client.post("/api/devices", json={"management_ip": "127.0.0.4"})
            assert unreachable.status_code == 502

            devices = client.get("/api/devices").json()
            assert len(devices) == 1
            assert devices[0]["device_id"] == "DEV-ONBOARD-01"
    finally:
        server.stop(grace=2.0)
        repo.close()


def test_device_crud_metadata_immutability_and_summary(tmp_path):
    repo, server, port = _start_sim_device(
        tmp_path / "dev2.db",
        device_id="DEV-CRUD-01",
        management_ip="127.0.0.1",
    )
    try:
        with _make_controller_client(tmp_path, port) as client:
            summary_empty = client.get("/api/summary")
            assert summary_empty.status_code == 200
            assert summary_empty.json() == {
                "total_devices": 0,
                "online_devices": 0,
                "offline_devices": 0,
                "unknown_devices": 0,
                "in_sync_devices": 0,
                "out_of_sync_devices": 0,
                "pending_devices": 0,
            }

            created = client.post("/api/devices", json={"management_ip": "127.0.0.1"}).json()
            rec_id = created["id"]

            listed = client.get("/api/devices").json()
            assert len(listed) == 1
            assert listed[0]["id"] == rec_id
            assert listed[0]["health_status"] == "UNKNOWN"
            assert listed[0]["sync_status"] == "IN_SYNC"

            detail = client.get(f"/api/devices/{rec_id}")
            assert detail.status_code == 200
            assert detail.json()["device_id"] == "DEV-CRUD-01"

            assert client.get("/api/devices/9999").status_code == 404

            # Immutable fields cannot be altered via PUT /api/devices/{id}
            assert (
                client.put(
                    f"/api/devices/{rec_id}",
                    json={"management_ip": "10.0.0.1"},
                ).status_code
                == 422
            )
            assert (
                client.put(
                    f"/api/devices/{rec_id}",
                    json={"device_id": "HACKED"},
                ).status_code
                == 422
            )
            valid_meta = client.put(f"/api/devices/{rec_id}", json={})
            assert valid_meta.status_code == 200
            assert valid_meta.json()["management_ip"] == "127.0.0.1"

            summary_one = client.get("/api/summary").json()
            assert summary_one["total_devices"] == 1
            assert summary_one["unknown_devices"] == 1
            assert summary_one["in_sync_devices"] == 1
            assert summary_one["pending_devices"] == 0

            deleted = client.delete(f"/api/devices/{rec_id}")
            assert deleted.status_code == 200
            assert deleted.json()["deleted"] is True
            assert client.get(f"/api/devices/{rec_id}").status_code == 404
            assert client.delete(f"/api/devices/{rec_id}").status_code == 404
    finally:
        server.stop(grace=2.0)
        repo.close()


def test_configuration_lifecycle_partial_updates_validation_and_failure_retention(tmp_path):
    db_path = tmp_path / "dev_cfg.db"
    repo, server, port = _start_sim_device(
        db_path,
        device_id="DEV-CFG-01",
        management_ip="127.0.0.1",
    )
    try:
        with _make_controller_client(tmp_path, port) as client:
            rec_id = client.post(
                "/api/devices", json={"management_ip": "127.0.0.1"}
            ).json()["id"]

            # Initial GET /config
            init_cfg = client.get(f"/api/devices/{rec_id}/config")
            assert init_cfg.status_code == 200
            assert init_cfg.json()["controller_configuration"]["config_version"] == 0
            assert init_cfg.json()["device_configuration"]["config_version"] == 0
            assert init_cfg.json()["device_reachable"] is True
            assert init_cfg.json()["sync_status"] == "IN_SYNC"

            # Validation checks: empty payload, empty string, invalid VLAN, invalid MAC, immutable IP
            assert client.put(f"/api/devices/{rec_id}/config", json={}).status_code == 422
            assert (
                client.put(f"/api/devices/{rec_id}/config", json={"ssid": "   "}).status_code
                == 422
            )
            assert (
                client.put(f"/api/devices/{rec_id}/config", json={"vlan_id": 0}).status_code
                == 422
            )
            assert (
                client.put(f"/api/devices/{rec_id}/config", json={"vlan_id": 4095}).status_code
                == 422
            )
            assert (
                client.put(
                    f"/api/devices/{rec_id}/config", json={"mac_address": "invalid-mac"}
                ).status_code
                == 422
            )
            assert (
                client.put(
                    f"/api/devices/{rec_id}/config",
                    json={"ssid": "Ok", "management_ip": "10.0.0.2"},
                ).status_code
                == 422
            )

            # Update v1: ssid, vlan_id, device_name
            v1_resp = client.put(
                f"/api/devices/{rec_id}/config",
                json={
                    "device_name": "AP-Floor-1",
                    "ssid": "Enterprise-WLAN",
                    "vlan_id": 120,
                },
            )
            assert v1_resp.status_code == 200
            v1_data = v1_resp.json()
            assert v1_data["applied"] is True
            assert v1_data["config_version"] == 1
            assert v1_data["applied_version"] == 1
            assert v1_data["sync_status"] == "IN_SYNC"
            assert v1_data["configuration"]["device_name"] == "AP-Floor-1"
            assert v1_data["configuration"]["ssid"] == "Enterprise-WLAN"
            assert v1_data["configuration"]["vlan_id"] == 120
            assert v1_data["configuration"]["mac_address"] is None

            # Verify simulated device SQLite agrees with controller desired config
            dev_applied = repo.get_applied_configuration()
            assert dev_applied.config_version == 1
            assert dev_applied.device_name == "AP-Floor-1"
            assert dev_applied.ssid == "Enterprise-WLAN"
            assert dev_applied.vlan_id == 120
            assert dev_applied.mac_address is None

            # Partial update v2: only mac_address & location -> preserves ssid, vlan_id, device_name
            v2_resp = client.put(
                f"/api/devices/{rec_id}/config",
                json={
                    "mac_address": "AA:BB:CC:DD:EE:11",
                    "location": "Building 1",
                },
            )
            assert v2_resp.status_code == 200
            v2_data = v2_resp.json()
            assert v2_data["config_version"] == 2
            assert v2_data["sync_status"] == "IN_SYNC"
            assert v2_data["configuration"]["device_name"] == "AP-Floor-1"
            assert v2_data["configuration"]["ssid"] == "Enterprise-WLAN"
            assert v2_data["configuration"]["vlan_id"] == 120
            assert v2_data["configuration"]["mac_address"] == "AA:BB:CC:DD:EE:11"
            assert v2_data["configuration"]["location"] == "Building 1"

            # Summary now shows in_sync_devices=1
            assert client.get("/api/summary").json()["in_sync_devices"] == 1

            # Stop the device and attempt v3 update -> 502, desired v3 retained, OUT_OF_SYNC
            server.stop(grace=1.0)
            repo.close()

            v3_fail = client.put(
                f"/api/devices/{rec_id}/config",
                json={"ssid": "Updated-While-Down"},
            )
            assert v3_fail.status_code == 502
            assert v3_fail.json()["sync_status"] == "OUT_OF_SYNC"
            assert v3_fail.json()["config_version"] == 3

            retained = client.get(f"/api/devices/{rec_id}/config").json()
            assert retained["sync_status"] == "OUT_OF_SYNC"
            assert retained["controller_configuration"]["config_version"] == 3
            assert retained["controller_configuration"]["ssid"] == "Updated-While-Down"
            assert retained["device_configuration"] is None
            assert retained["device_reachable"] is False
            assert retained["last_error"] is not None
            assert client.get("/api/summary").json()["out_of_sync_devices"] == 1

            # Restart device on the SAME port and retry pushing the same desired v3 -> version must stay 3!
            repo2, server2, _ = _start_sim_device(
                db_path,
                device_id="DEV-CFG-01",
                management_ip="127.0.0.1",
                port=port,
            )
            try:
                v3_retry = client.put(
                    f"/api/devices/{rec_id}/config",
                    json={"ssid": "Updated-While-Down"},
                )
                assert v3_retry.status_code == 200
                assert v3_retry.json()["applied"] is True
                assert v3_retry.json()["config_version"] == 3
                assert v3_retry.json()["applied_version"] == 3
                assert v3_retry.json()["sync_status"] == "IN_SYNC"
                assert repo2.get_applied_configuration().ssid == "Updated-While-Down"
                assert repo2.get_applied_configuration().config_version == 3
            finally:
                server2.stop(grace=1.0)
                repo2.close()
    finally:
        server.stop(grace=1.0)
        repo.close()
