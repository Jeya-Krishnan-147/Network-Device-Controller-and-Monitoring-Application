"""End-to-end gRPC integration tests for the simulated network device server."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import os
import signal
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import grpc
import pytest

from device.app.core.config import DeviceConfig
from device.app.grpc_server.server import DeviceGrpcServer
from device.app.models.device import DeviceIdentity
from device.app.repositories.sqlite_repository import SQLiteDeviceRepository
from device.app.services.device_service import DeviceService
from shared.proto import device_pb2, device_pb2_grpc


def _start_test_device(db_path, device_id="DEVICE_001", management_ip="192.168.10.101"):
    config = DeviceConfig(
        device_id=device_id,
        management_ip=management_ip,
        grpc_port=50051,
        database_path=db_path,
    )
    repo = SQLiteDeviceRepository(db_path)
    repo.initialize(DeviceIdentity(device_id=device_id, management_ip=management_ip))
    service = DeviceService(config, repo)
    server = DeviceGrpcServer(service, host="127.0.0.1", port=0, max_workers=4)
    port = server.start()
    return repo, server, port


def test_full_grpc_lifecycle_and_persistence_across_restart(tmp_path):
    db_path = tmp_path / "device_integration.db"
    repo, server, port = _start_test_device(db_path)

    try:
        with grpc.insecure_channel(f"127.0.0.1:{port}") as channel:
            stub = device_pb2_grpc.DeviceServiceStub(channel)

            # 1. GetDeviceInfo
            info = stub.GetDeviceInfo(device_pb2.DeviceInfoRequest(request_id="req-info-1"))
            assert info.device_id == "DEVICE_001"
            assert info.management_ip == "192.168.10.101"

            # 2. Initial GetConfiguration must return NULLs and version 0
            initial_cfg = stub.GetConfiguration(
                device_pb2.GetConfigurationRequest(request_id="req-get-0")
            )
            assert initial_cfg.applied_version == 0
            assert initial_cfg.configuration.config_version == 0
            for field in (
                "device_name",
                "mac_address",
                "ssid",
                "vlan_id",
                "location",
                "device_type",
            ):
                assert not initial_cfg.configuration.HasField(field)

            # 3. Echo health check
            echo_resp = stub.Echo(device_pb2.EchoRequest(request_id="hc-001"))
            assert echo_resp.request_id == "hc-001"
            assert echo_resp.device_id == "DEVICE_001"
            assert echo_resp.success is True
            datetime.fromisoformat(echo_resp.timestamp.replace("Z", "+00:00"))

            # 4. ApplyConfiguration v1 with partial fields (omitted fields stay NULL)
            apply_v1 = stub.ApplyConfiguration(
                device_pb2.ApplyConfigurationRequest(
                    request_id="apply-1",
                    configuration=device_pb2.DeviceConfiguration(
                        device_name="AP-North-1",
                        ssid="Campus-WiFi",
                        vlan_id=110,
                        config_version=1,
                    ),
                )
            )
            assert apply_v1.success is True
            assert apply_v1.applied_version == 1

            cfg_v1 = stub.GetConfiguration(device_pb2.GetConfigurationRequest())
            assert cfg_v1.applied_version == 1
            assert cfg_v1.configuration.device_name == "AP-North-1"
            assert cfg_v1.configuration.ssid == "Campus-WiFi"
            assert cfg_v1.configuration.vlan_id == 110
            assert not cfg_v1.configuration.HasField("mac_address")
            assert not cfg_v1.configuration.HasField("location")
            assert not cfg_v1.configuration.HasField("device_type")

            # 5. ApplyConfiguration v2 with all fields populated
            apply_v2 = stub.ApplyConfiguration(
                device_pb2.ApplyConfigurationRequest(
                    request_id="apply-2",
                    configuration=device_pb2.DeviceConfiguration(
                        device_name="AP-North-1",
                        mac_address="AA:BB:CC:DD:EE:01",
                        ssid="Campus-Secure",
                        vlan_id=200,
                        location="North Wing",
                        device_type="WiFi6-AP",
                        config_version=2,
                    ),
                )
            )
            assert apply_v2.success is True
            assert apply_v2.applied_version == 2

            # 6. Older version v1 must be rejected cleanly
            stale_resp = stub.ApplyConfiguration(
                device_pb2.ApplyConfigurationRequest(
                    request_id="apply-stale",
                    configuration=device_pb2.DeviceConfiguration(
                        device_name="Stale-AP",
                        config_version=1,
                    ),
                )
            )
            assert stale_resp.success is False
            assert stale_resp.applied_version == 2

            # 7. Repeating v2 identically is idempotent
            repeat_resp = stub.ApplyConfiguration(
                device_pb2.ApplyConfigurationRequest(
                    request_id="apply-repeat",
                    configuration=device_pb2.DeviceConfiguration(
                        device_name="AP-North-1",
                        mac_address="AA:BB:CC:DD:EE:01",
                        ssid="Campus-Secure",
                        vlan_id=200,
                        location="North Wing",
                        device_type="WiFi6-AP",
                        config_version=2,
                    ),
                )
            )
            assert repeat_resp.success is True
            assert repeat_resp.applied_version == 2

            # 8. Invalid gRPC payloads return INVALID_ARGUMENT and do not corrupt state
            with pytest.raises(grpc.RpcError) as exc_info:
                stub.ApplyConfiguration(
                    device_pb2.ApplyConfigurationRequest(
                        configuration=device_pb2.DeviceConfiguration(
                            ssid="Bad-VLAN",
                            vlan_id=5000,
                            config_version=3,
                        )
                    )
                )
            assert exc_info.value.code() == grpc.StatusCode.INVALID_ARGUMENT

            with pytest.raises(grpc.RpcError) as missing_cfg_exc:
                stub.ApplyConfiguration(device_pb2.ApplyConfigurationRequest())
            assert missing_cfg_exc.value.code() == grpc.StatusCode.INVALID_ARGUMENT

            with pytest.raises(grpc.RpcError) as bad_echo_exc:
                stub.Echo(device_pb2.EchoRequest(request_id="   "))
            assert bad_echo_exc.value.code() == grpc.StatusCode.INVALID_ARGUMENT

            # 9. Concurrent Echo and GetConfiguration requests succeed cleanly
            def _concurrent_echo(idx: int):
                return stub.Echo(device_pb2.EchoRequest(request_id=f"conc-{idx}"))

            with ThreadPoolExecutor(max_workers=4) as pool:
                echoes = list(pool.map(_concurrent_echo, range(8)))
            assert all(e.success and e.device_id == "DEVICE_001" for e in echoes)

            # Management IP must remain immutable regardless of configuration updates
            info_after = stub.GetDeviceInfo(device_pb2.DeviceInfoRequest())
            assert info_after.management_ip == "192.168.10.101"
    finally:
        server.stop(grace=2.0)
        repo.close()

    # Restart a fresh server against the persisted SQLite database
    repo2, server2, port2 = _start_test_device(db_path)
    try:
        with grpc.insecure_channel(f"127.0.0.1:{port2}") as channel2:
            stub2 = device_pb2_grpc.DeviceServiceStub(channel2)
            persisted = stub2.GetConfiguration(device_pb2.GetConfigurationRequest())
            assert persisted.applied_version == 2
            assert persisted.configuration.device_name == "AP-North-1"
            assert persisted.configuration.mac_address == "AA:BB:CC:DD:EE:01"
            assert persisted.configuration.ssid == "Campus-Secure"
            assert persisted.configuration.vlan_id == 200
            assert persisted.configuration.location == "North Wing"
            assert persisted.configuration.device_type == "WiFi6-AP"
    finally:
        server2.stop(grace=2.0)
        repo2.close()

    with sqlite3.connect(db_path) as raw_conn:
        assert raw_conn.execute("SELECT COUNT(*) FROM device_identity;").fetchone()[0] == 1
        assert raw_conn.execute("SELECT COUNT(*) FROM applied_configuration;").fetchone()[0] == 1


def _reserve_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_device_main_subprocess_starts_serves_and_shuts_down_gracefully(tmp_path):
    """Launch device.app.main as a subprocess, send RPCs, and verify graceful SIGTERM shutdown."""
    project_root = Path(__file__).resolve().parents[2]
    db_path = tmp_path / "proc_device.db"
    port = _reserve_free_port()

    env = os.environ.copy()
    env.update(
        {
            "DEVICE_ID": "DEVICE_SUBPROC_01",
            "MANAGEMENT_IP": "192.168.10.150",
            "GRPC_PORT": str(port),
            "DEVICE_DATABASE_PATH": str(db_path),
            "PYTHONPATH": str(project_root),
        }
    )

    proc = subprocess.Popen(
        [sys.executable, "-m", "device.app.main"],
        cwd=project_root,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        with grpc.insecure_channel(f"127.0.0.1:{port}") as channel:
            grpc.channel_ready_future(channel).result(timeout=5.0)
            stub = device_pb2_grpc.DeviceServiceStub(channel)
            info = stub.GetDeviceInfo(device_pb2.DeviceInfoRequest())
            assert info.device_id == "DEVICE_SUBPROC_01"
            assert info.management_ip == "192.168.10.150"

            echo = stub.Echo(device_pb2.EchoRequest(request_id="sigterm-check"))
            assert echo.success is True
            assert echo.device_id == "DEVICE_SUBPROC_01"

        proc.send_signal(signal.SIGTERM)
        stdout, stderr = proc.communicate(timeout=10.0)
        assert proc.returncode == 0, f"Unexpected stderr: {stderr}"
        assert "shutdown complete" in stdout.lower()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5.0)

