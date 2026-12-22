"""Contract and code-generation validation tests for proto/device.proto."""

import subprocess
import sys
from pathlib import Path

from shared.proto import device_pb2, device_pb2_grpc


PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


class _DummyChannel:
    """Minimal gRPC channel stub for inspecting DeviceServiceStub bindings without networking."""

    def __init__(self):
        self.registered_methods = {}

    def unary_unary(self, method, **kwargs):
        self.registered_methods[method] = kwargs
        return lambda request, **call_kwargs: (method, request)


def test_generated_modules_importable_from_controller_and_device_contexts():
    """Verify generated shared.proto modules can be imported from controller and device dirs."""
    import_stmt = (
        "from shared.proto import device_pb2, device_pb2_grpc; "
        "assert hasattr(device_pb2, 'DeviceConfiguration'); "
        "assert hasattr(device_pb2_grpc, 'DeviceServiceStub')"
    )
    for subdir in ("controller", "device"):
        result = subprocess.run(
            [sys.executable, "-c", import_stmt],
            cwd=PROJECT_ROOT / subdir,
            env={"PYTHONPATH": str(PROJECT_ROOT)},
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, (
            f"Import failed from {subdir}: {result.stderr}"
        )


def test_device_info_request_and_response():
    """Verify DeviceInfoRequest instantiation and DeviceInfoResponse identity fields."""
    empty_req = device_pb2.DeviceInfoRequest()
    assert not empty_req.HasField("request_id")

    req = device_pb2.DeviceInfoRequest(request_id="info-001")
    req_roundtrip = device_pb2.DeviceInfoRequest.FromString(req.SerializeToString())
    assert req_roundtrip.request_id == "info-001"

    resp = device_pb2.DeviceInfoResponse(
        device_id="device-01",
        management_ip="192.0.2.10",
    )
    resp_roundtrip = device_pb2.DeviceInfoResponse.FromString(resp.SerializeToString())
    assert resp_roundtrip.device_id == "device-01"
    assert resp_roundtrip.management_ip == "192.0.2.10"


def test_device_configuration_unset_optional_fields():
    """Verify DeviceConfiguration distinguishes unset (NULL) fields from zero/empty defaults."""
    unset_cfg = device_pb2.DeviceConfiguration()
    optional_fields = (
        "device_name",
        "mac_address",
        "ssid",
        "vlan_id",
        "location",
        "device_type",
        "config_version",
    )
    for field in optional_fields:
        assert not unset_cfg.HasField(field), f"Expected {field} to be unset initially"

    # Explicit zero/empty values must still report as present after serialization.
    default_like_cfg = device_pb2.DeviceConfiguration(
        ssid="",
        vlan_id=0,
        config_version=0,
    )
    roundtrip = device_pb2.DeviceConfiguration.FromString(
        default_like_cfg.SerializeToString()
    )
    assert roundtrip.HasField("ssid") and roundtrip.ssid == ""
    assert roundtrip.HasField("vlan_id") and roundtrip.vlan_id == 0
    assert roundtrip.HasField("config_version") and roundtrip.config_version == 0
    assert not roundtrip.HasField("device_name")
    assert not roundtrip.HasField("mac_address")
    assert not roundtrip.HasField("location")
    assert not roundtrip.HasField("device_type")


def test_device_configuration_populated_fields_and_types():
    """Verify DeviceConfiguration stores and serializes all populated fields."""
    cfg = device_pb2.DeviceConfiguration(
        device_name="ap-floor-1",
        mac_address="00:11:22:33:44:55",
        ssid="Corp-WLAN",
        vlan_id=100,
        location="Building A - Floor 1",
        device_type="AccessPoint",
        config_version=7,
    )
    roundtrip = device_pb2.DeviceConfiguration.FromString(cfg.SerializeToString())
    assert roundtrip.device_name == "ap-floor-1"
    assert roundtrip.mac_address == "00:11:22:33:44:55"
    assert roundtrip.ssid == "Corp-WLAN"
    assert isinstance(roundtrip.vlan_id, int)
    assert roundtrip.vlan_id == 100
    assert roundtrip.location == "Building A - Floor 1"
    assert roundtrip.device_type == "AccessPoint"
    assert isinstance(roundtrip.config_version, int)
    assert roundtrip.config_version == 7


def test_apply_configuration_serialization_and_version_acknowledgment():
    """Verify ApplyConfiguration request/response serialization and version preservation."""
    req = device_pb2.ApplyConfigurationRequest(
        request_id="apply-42",
        configuration=device_pb2.DeviceConfiguration(
            device_name="ap-lobby",
            ssid="Guest-WiFi",
            vlan_id=20,
            config_version=12,
        ),
    )
    req_rt = device_pb2.ApplyConfigurationRequest.FromString(req.SerializeToString())
    assert req_rt.request_id == "apply-42"
    assert req_rt.configuration.device_name == "ap-lobby"
    assert req_rt.configuration.ssid == "Guest-WiFi"
    assert req_rt.configuration.vlan_id == 20
    assert req_rt.configuration.config_version == 12
    assert not req_rt.configuration.HasField("location")

    ack = device_pb2.ApplyConfigurationResponse(
        success=True,
        applied_version=12,
        message="Configuration version 12 applied.",
    )
    ack_rt = device_pb2.ApplyConfigurationResponse.FromString(ack.SerializeToString())
    assert ack_rt.success is True
    assert ack_rt.HasField("applied_version")
    assert ack_rt.applied_version == 12
    assert ack_rt.message == "Configuration version 12 applied."

    failed_ack = device_pb2.ApplyConfigurationResponse(
        success=False,
        message="Validation failed before applying.",
    )
    failed_rt = device_pb2.ApplyConfigurationResponse.FromString(
        failed_ack.SerializeToString()
    )
    assert failed_rt.success is False
    assert not failed_rt.HasField("applied_version")


def test_get_configuration_request_and_response():
    """Verify GetConfiguration supports both initial NULL state and versioned config."""
    req = device_pb2.GetConfigurationRequest(request_id="get-1")
    req_rt = device_pb2.GetConfigurationRequest.FromString(req.SerializeToString())
    assert req_rt.request_id == "get-1"

    empty_resp = device_pb2.GetConfigurationResponse(
        configuration=device_pb2.DeviceConfiguration()
    )
    empty_rt = device_pb2.GetConfigurationResponse.FromString(
        empty_resp.SerializeToString()
    )
    assert not empty_rt.HasField("applied_version")
    assert not empty_rt.configuration.HasField("ssid")

    populated_resp = device_pb2.GetConfigurationResponse(
        configuration=device_pb2.DeviceConfiguration(ssid="Main-WLAN", config_version=3),
        applied_version=3,
    )
    populated_rt = device_pb2.GetConfigurationResponse.FromString(
        populated_resp.SerializeToString()
    )
    assert populated_rt.applied_version == 3
    assert populated_rt.configuration.ssid == "Main-WLAN"
    assert populated_rt.configuration.config_version == 3


def test_echo_request_and_response_serialization():
    """Verify EchoRequest and EchoResponse serialize and deserialize cleanly."""
    req = device_pb2.EchoRequest(request_id="echo-99")
    req_rt = device_pb2.EchoRequest.FromString(req.SerializeToString())
    assert req_rt.request_id == "echo-99"

    resp = device_pb2.EchoResponse(
        request_id="echo-99",
        device_id="device-03",
        success=True,
        timestamp="2026-12-15T12:00:00Z",
    )
    resp_rt = device_pb2.EchoResponse.FromString(resp.SerializeToString())
    assert resp_rt.request_id == "echo-99"
    assert resp_rt.device_id == "device-03"
    assert resp_rt.success is True
    assert resp_rt.timestamp == "2026-12-15T12:00:00Z"


def test_device_service_stub_and_descriptor_expose_four_unary_rpcs():
    """Verify DeviceService defines and exposes exactly the four expected unary RPCs."""
    expected_rpcs = {
        "GetDeviceInfo",
        "ApplyConfiguration",
        "GetConfiguration",
        "Echo",
    }

    service_desc = device_pb2.DESCRIPTOR.services_by_name["DeviceService"]
    actual_rpcs = {method.name for method in service_desc.methods}
    assert actual_rpcs == expected_rpcs

    for method in service_desc.methods:
        assert not method.client_streaming, f"{method.name} must not use client streaming"
        assert not method.server_streaming, f"{method.name} must not use server streaming"

    channel = _DummyChannel()
    stub = device_pb2_grpc.DeviceServiceStub(channel)
    for rpc_name in expected_rpcs:
        assert callable(getattr(stub, rpc_name, None)), (
            f"DeviceServiceStub missing callable {rpc_name}"
        )
        assert callable(getattr(device_pb2_grpc.DeviceServiceServicer, rpc_name, None)), (
            f"DeviceServiceServicer missing method {rpc_name}"
        )
