"""Controller-side gRPC client communicating with simulated network devices."""

from dataclasses import dataclass
import logging
import uuid

import grpc

from controller.app.core.exceptions import DeviceCommunicationError
from controller.app.models.controller import CONFIG_FIELD_NAMES, DeviceConfigurationRecord
from shared.proto import device_pb2, device_pb2_grpc


logger = logging.getLogger("controller.grpc_client")


@dataclass(frozen=True)
class RemoteDeviceInfo:
    """Identity returned by a device's GetDeviceInfo RPC."""

    device_id: str
    management_ip: str


@dataclass(frozen=True)
class RemoteDeviceConfiguration:
    """Applied configuration returned by a device's GetConfiguration RPC."""

    device_name: str | None
    mac_address: str | None
    ssid: str | None
    vlan_id: int | None
    location: str | None
    device_type: str | None
    config_version: int
    applied_version: int | None


@dataclass(frozen=True)
class RemoteApplyResult:
    """Acknowledgment returned by a device's ApplyConfiguration RPC."""

    success: bool
    applied_version: int | None
    message: str


@dataclass(frozen=True)
class RemoteEchoResult:
    """Response returned by a device's Echo health-check RPC."""

    request_id: str
    device_id: str
    success: bool
    timestamp: str


class GrpcDeviceClient:
    """Reusable gRPC client for all DeviceService RPCs with deadlines and cleanup."""

    def __init__(
        self,
        *,
        default_port: int = 50051,
        timeout_seconds: float = 5.0,
    ) -> None:
        self._default_port = default_port
        self._timeout_seconds = timeout_seconds

    @property
    def default_port(self) -> int:
        return self._default_port

    @property
    def timeout_seconds(self) -> float:
        return self._timeout_seconds

    def _target(self, management_ip: str, port: int | None = None) -> str:
        resolved_port = self._default_port if port is None else port
        return f"{management_ip}:{resolved_port}"

    def _handle_rpc_error(self, target: str, operation: str, exc: grpc.RpcError) -> DeviceCommunicationError:
        code = exc.code()
        details = exc.details() or "no additional details"
        logger.warning("gRPC %s to %s failed (%s): %s", operation, target, code.name, details)
        if code == grpc.StatusCode.DEADLINE_EXCEEDED:
            return DeviceCommunicationError(
                f"gRPC {operation} to {target} timed out after {self._timeout_seconds}s."
            )
        if code == grpc.StatusCode.UNAVAILABLE:
            return DeviceCommunicationError(
                f"Device at {target} is unreachable during {operation}: {details}"
            )
        return DeviceCommunicationError(
            f"gRPC {operation} to {target} failed ({code.name}): {details}"
        )

    def get_device_info(
        self,
        management_ip: str,
        *,
        port: int | None = None,
        request_id: str | None = None,
    ) -> RemoteDeviceInfo:
        """Invoke GetDeviceInfo RPC on the target device."""
        target = self._target(management_ip, port)
        req = device_pb2.DeviceInfoRequest(request_id=request_id or str(uuid.uuid4()))
        try:
            with grpc.insecure_channel(target) as channel:
                stub = device_pb2_grpc.DeviceServiceStub(channel)
                response = stub.GetDeviceInfo(req, timeout=self._timeout_seconds)
        except grpc.RpcError as exc:
            raise self._handle_rpc_error(target, "GetDeviceInfo", exc) from exc

        return RemoteDeviceInfo(
            device_id=response.device_id,
            management_ip=response.management_ip,
        )

    def get_configuration(
        self,
        management_ip: str,
        *,
        port: int | None = None,
        request_id: str | None = None,
    ) -> RemoteDeviceConfiguration:
        """Invoke GetConfiguration RPC on the target device."""
        target = self._target(management_ip, port)
        req = device_pb2.GetConfigurationRequest(request_id=request_id or str(uuid.uuid4()))
        try:
            with grpc.insecure_channel(target) as channel:
                stub = device_pb2_grpc.DeviceServiceStub(channel)
                response = stub.GetConfiguration(req, timeout=self._timeout_seconds)
        except grpc.RpcError as exc:
            raise self._handle_rpc_error(target, "GetConfiguration", exc) from exc

        pb_cfg = response.configuration
        extracted = {
            field_name: (getattr(pb_cfg, field_name) if pb_cfg.HasField(field_name) else None)
            for field_name in CONFIG_FIELD_NAMES
        }
        return RemoteDeviceConfiguration(
            device_name=extracted["device_name"],
            mac_address=extracted["mac_address"],
            ssid=extracted["ssid"],
            vlan_id=extracted["vlan_id"],
            location=extracted["location"],
            device_type=extracted["device_type"],
            config_version=pb_cfg.config_version if pb_cfg.HasField("config_version") else 0,
            applied_version=(
                response.applied_version if response.HasField("applied_version") else None
            ),
        )

    def apply_configuration(
        self,
        management_ip: str,
        config: DeviceConfigurationRecord,
        *,
        port: int | None = None,
        request_id: str | None = None,
    ) -> RemoteApplyResult:
        """Push complete desired configuration to the target device via ApplyConfiguration RPC."""
        target = self._target(management_ip, port)
        pb_cfg = device_pb2.DeviceConfiguration()
        for field_name in CONFIG_FIELD_NAMES:
            value = getattr(config, field_name)
            if value is not None:
                setattr(pb_cfg, field_name, value)
        pb_cfg.config_version = config.config_version

        req = device_pb2.ApplyConfigurationRequest(
            configuration=pb_cfg,
            request_id=request_id or str(uuid.uuid4()),
        )
        try:
            with grpc.insecure_channel(target) as channel:
                stub = device_pb2_grpc.DeviceServiceStub(channel)
                response = stub.ApplyConfiguration(req, timeout=self._timeout_seconds)
        except grpc.RpcError as exc:
            raise self._handle_rpc_error(target, "ApplyConfiguration", exc) from exc

        return RemoteApplyResult(
            success=bool(response.success),
            applied_version=(
                response.applied_version if response.HasField("applied_version") else None
            ),
            message=response.message,
        )

    def echo(
        self,
        management_ip: str,
        *,
        request_id: str | None = None,
        port: int | None = None,
    ) -> RemoteEchoResult:
        """Invoke unary Echo health-check RPC on the target device."""
        target = self._target(management_ip, port)
        req = device_pb2.EchoRequest(request_id=request_id or str(uuid.uuid4()))
        try:
            with grpc.insecure_channel(target) as channel:
                stub = device_pb2_grpc.DeviceServiceStub(channel)
                response = stub.Echo(req, timeout=self._timeout_seconds)
        except grpc.RpcError as exc:
            raise self._handle_rpc_error(target, "Echo", exc) from exc

        return RemoteEchoResult(
            request_id=response.request_id,
            device_id=response.device_id,
            success=bool(response.success),
            timestamp=response.timestamp,
        )
