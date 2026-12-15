"""Integration tests for controller gRPC client against a real simulated device."""

from concurrent.futures import ThreadPoolExecutor
import socket
import time

import grpc
import pytest

from controller.app.core.exceptions import DeviceCommunicationError
from controller.app.grpc.device_client import GrpcDeviceClient
from controller.app.models.controller import DeviceConfigurationRecord
from device.app.core.config import DeviceConfig
from device.app.grpc_server.server import DeviceGrpcServer
from device.app.models.device import DeviceIdentity
from device.app.repositories.sqlite_repository import SQLiteDeviceRepository
from device.app.services.device_service import DeviceService
from shared.proto import device_pb2, device_pb2_grpc


def _start_real_device(tmp_path, device_id="DEV-GRPC-01", management_ip="127.0.0.1"):
    db_path = tmp_path / "real_device.db"
    cfg = DeviceConfig(
        device_id=device_id,
        management_ip=management_ip,
        grpc_port=50051,
        database_path=db_path,
    )
    repo = SQLiteDeviceRepository(db_path)
    repo.initialize(DeviceIdentity(device_id=device_id, management_ip=management_ip))
    service = DeviceService(cfg, repo)
    server = DeviceGrpcServer(service, host="127.0.0.1", port=0, max_workers=4)
    port = server.start()
    return repo, server, port


def test_grpc_client_all_four_rpcs_against_real_device(tmp_path):
    repo, server, port = _start_real_device(tmp_path)
    client = GrpcDeviceClient(default_port=port, timeout_seconds=5.0)

    try:
        info = client.get_device_info("127.0.0.1")
        assert info.device_id == "DEV-GRPC-01"
        assert info.management_ip == "127.0.0.1"

        initial_cfg = client.get_configuration("127.0.0.1")
        assert initial_cfg.applied_version == 0
        assert initial_cfg.ssid is None
        assert initial_cfg.vlan_id is None

        echo_res = client.echo("127.0.0.1", request_id="echo-client-1")
        assert echo_res.request_id == "echo-client-1"
        assert echo_res.device_id == "DEV-GRPC-01"
        assert echo_res.success is True
        assert echo_res.timestamp

        desired = DeviceConfigurationRecord(
            id=1,
            device_record_id=1,
            device_name="AP-Test-1",
            mac_address="AA:BB:CC:DD:EE:FF",
            ssid="Lab-WiFi",
            vlan_id=42,
            location=None,
            device_type=None,
            config_version=1,
            last_config_update=None,
            updated_at="2026-12-15T12:00:00Z",
        )
        apply_res = client.apply_configuration("127.0.0.1", desired)
        assert apply_res.success is True
        assert apply_res.applied_version == 1

        applied_cfg = client.get_configuration("127.0.0.1")
        assert applied_cfg.applied_version == 1
        assert applied_cfg.device_name == "AP-Test-1"
        assert applied_cfg.mac_address == "AA:BB:CC:DD:EE:FF"
        assert applied_cfg.ssid == "Lab-WiFi"
        assert applied_cfg.vlan_id == 42
        assert applied_cfg.location is None
        assert applied_cfg.device_type is None
    finally:
        server.stop(grace=2.0)
        repo.close()


def test_grpc_client_handles_unreachable_device():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        unused_port = sock.getsockname()[1]

    client = GrpcDeviceClient(default_port=unused_port, timeout_seconds=1.0)
    with pytest.raises(DeviceCommunicationError):
        client.get_device_info("127.0.0.1")


class _SlowServicer(device_pb2_grpc.DeviceServiceServicer):
    def Echo(self, request, context):
        time.sleep(0.5)
        return device_pb2.EchoResponse(
            request_id=request.request_id,
            device_id="SLOW-DEV",
            success=True,
            timestamp="2026-12-15T12:00:00Z",
        )


def test_grpc_client_handles_timeout():
    server = grpc.server(ThreadPoolExecutor(max_workers=2))
    device_pb2_grpc.add_DeviceServiceServicer_to_server(_SlowServicer(), server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    try:
        client = GrpcDeviceClient(default_port=port, timeout_seconds=0.1)
        with pytest.raises(DeviceCommunicationError, match="timed out"):
            client.echo("127.0.0.1", request_id="timeout-test")
    finally:
        server.stop(grace=1.0).wait(timeout=2.0)
