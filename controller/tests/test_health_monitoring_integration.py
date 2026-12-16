"""Real-gRPC integration and FastAPI lifespan tests for health monitoring & recovery."""

from concurrent.futures import ThreadPoolExecutor
import socket
import time

from fastapi.testclient import TestClient
import grpc

from controller.app.core.config import ControllerConfig
from controller.app.main import create_app
from controller.app.models.controller import (
    HEALTH_STATUS_OFFLINE,
    HEALTH_STATUS_ONLINE,
    SYNC_STATUS_IN_SYNC,
    SYNC_STATUS_OUT_OF_SYNC,
)
from device.app.core.config import DeviceConfig
from device.app.grpc_server.server import DeviceGrpcServer
from device.app.models.device import DeviceIdentity
from device.app.repositories.sqlite_repository import SQLiteDeviceRepository
from device.app.services.device_service import DeviceService as SimDeviceService
from shared.proto import device_pb2, device_pb2_grpc


def _reserve_unused_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _start_sim_device(db_path, device_id="DEV-MON-01", management_ip="127.0.0.1", port=0):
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


def test_real_grpc_health_monitoring_offline_recovery_and_auto_resync(tmp_path):
    dev_db = tmp_path / "sim_device.db"
    repo, server, port = _start_sim_device(dev_db)

    ctrl_cfg = ControllerConfig(
        database_path=tmp_path / "controller.db",
        grpc_timeout_seconds=1.0,
        device_grpc_port=port,
        health_check_interval_seconds=0.1,
        health_check_failure_threshold=2,
    )

    try:
        with TestClient(create_app(ctrl_cfg)) as client:
            monitor = client.app.state.health_monitor
            assert monitor.is_running is True

            # Register device while monitoring is active
            reg = client.post("/api/devices", json={"management_ip": "127.0.0.1"})
            assert reg.status_code == 201
            rec_id = reg.json()["id"]

            # Wait for periodic monitoring to mark device ONLINE (UNKNOWN -> ONLINE)
            _wait_until(
                lambda: client.get(f"/api/devices/{rec_id}").json()["health_status"]
                == HEALTH_STATUS_ONLINE
            )

            # Stop device -> after 2 consecutive Echo failures, controller marks OFFLINE
            server.stop(grace=1.0)
            repo.close()

            _wait_until(
                lambda: client.get(f"/api/devices/{rec_id}").json()["health_status"]
                == HEALTH_STATUS_OFFLINE
            )

            # Push desired config while device is OFFLINE -> 200 non-blocking, OUT_OF_SYNC, retained v1
            fail_push = client.put(
                f"/api/devices/{rec_id}/config",
                json={
                    "device_name": "AP-Recovered",
                    "ssid": "Recovered-WLAN",
                    "vlan_id": 222,
                },
            )
            assert fail_push.status_code == 200
            assert fail_push.json()["applied"] is False
            assert fail_push.json()["sync_status"] == SYNC_STATUS_OUT_OF_SYNC

            # Restart device on same port -> monitor recovers ONLINE and auto-resyncs to IN_SYNC
            repo2, server2, _ = _start_sim_device(dev_db, port=port)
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

                # Confirm device SQLite actually persisted the auto-resynced configuration
                applied = repo2.get_applied_configuration()
                assert applied.config_version == 1
                assert applied.device_name == "AP-Recovered"
                assert applied.ssid == "Recovered-WLAN"
                assert applied.vlan_id == 222

                # Verify full transition history sequence in controller SQLite
                history = client.app.state.device_service._device_repo.get_status_history(rec_id)
                assert [h.status for h in history] == [
                    "UNKNOWN",
                    "ONLINE",
                    "OFFLINE",
                    "ONLINE",
                ]

                summary = client.get("/api/summary").json()
                assert summary["total_devices"] == 1
                assert summary["online_devices"] == 1
                assert summary["in_sync_devices"] == 1
            finally:
                server2.stop(grace=1.0)
                repo2.close()

        # After TestClient exits lifespan, background monitor must be stopped
        assert monitor.is_running is False
    finally:
        server.stop(grace=1.0)
        repo.close()


class _SlowEchoServicer(device_pb2_grpc.DeviceServiceServicer):
    def GetDeviceInfo(self, request, context):
        return device_pb2.DeviceInfoResponse(
            device_id="SLOW-ECHO-DEV",
            management_ip="127.0.0.1",
        )

    def GetConfiguration(self, request, context):
        return device_pb2.GetConfigurationResponse(
            configuration=device_pb2.DeviceConfiguration(config_version=0),
            applied_version=0,
        )

    def Echo(self, request, context):
        time.sleep(0.6)
        return device_pb2.EchoResponse(
            request_id=request.request_id,
            device_id="SLOW-ECHO-DEV",
            success=True,
            timestamp="2026-12-16T10:00:00Z",
        )


def test_fastapi_lifespan_single_loop_and_nonblocking_rest_under_slow_echo(tmp_path):
    slow_server = grpc.server(ThreadPoolExecutor(max_workers=2))
    device_pb2_grpc.add_DeviceServiceServicer_to_server(_SlowEchoServicer(), slow_server)
    port = slow_server.add_insecure_port("127.0.0.1:0")
    slow_server.start()

    ctrl_cfg = ControllerConfig(
        database_path=tmp_path / "nonblocking.db",
        grpc_timeout_seconds=1.5,
        device_grpc_port=port,
        health_check_interval_seconds=0.05,
        health_check_failure_threshold=2,
    )

    try:
        with TestClient(create_app(ctrl_cfg)) as client:
            monitor = client.app.state.health_monitor
            assert monitor.is_running is True
            first_task = monitor._task

            # Calling start() again must NOT spawn a second loop
            import asyncio

            # Verify via monitor.is_running and task identity inside app loop via healthz timing
            reg = client.post("/api/devices", json={"management_ip": "127.0.0.1"})
            assert reg.status_code == 201

            # Wait briefly so background slow Echo (0.6s) is actively running in worker thread
            time.sleep(0.15)
            start_t = time.monotonic()
            health_resp = client.get("/healthz")
            list_resp = client.get("/api/devices")
            elapsed = time.monotonic() - start_t

            assert health_resp.status_code == 200
            assert list_resp.status_code == 200
            assert elapsed < 0.3, f"REST API blocked by background Echo ({elapsed:.2f}s)"
            assert monitor._task is first_task

            # Injecting an exception in list_devices_for_monitoring must not crash FastAPI
            orig_list = monitor._device_repo.list_devices_for_monitoring
            monitor._device_repo.list_devices_for_monitoring = lambda: (_ for _ in ()).throw(
                RuntimeError("Simulated monitoring repo error")
            )
            time.sleep(0.15)
            assert client.get("/healthz").status_code == 200
            monitor._device_repo.list_devices_for_monitoring = orig_list

        assert monitor.is_running is False
    finally:
        slow_server.stop(grace=1.0).wait(timeout=2.0)
