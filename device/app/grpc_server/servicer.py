"""gRPC DeviceServiceServicer mapping Protobuf messages to DeviceService."""

import logging

import grpc

from device.app.core.exceptions import (
    DeviceIdentityMismatchError,
    InvalidConfigurationError,
    PersistenceError,
)
from device.app.models.device import AppliedConfiguration, CONFIG_FIELD_NAMES
from device.app.services.device_service import DeviceService
from shared.proto import device_pb2, device_pb2_grpc


logger = logging.getLogger("device.grpc_servicer")


def _extract_optional_fields(pb_config: device_pb2.DeviceConfiguration) -> dict[str, object | None]:
    """Extract optional configuration fields preserving unset values as None."""
    return {
        field_name: (getattr(pb_config, field_name) if pb_config.HasField(field_name) else None)
        for field_name in CONFIG_FIELD_NAMES
    }


def _to_proto_config(config: AppliedConfiguration) -> device_pb2.DeviceConfiguration:
    """Convert internal AppliedConfiguration to Protobuf preserving NULLs as unset."""
    pb_config = device_pb2.DeviceConfiguration()
    for field_name in CONFIG_FIELD_NAMES:
        value = getattr(config, field_name)
        if value is not None:
            setattr(pb_config, field_name, value)
    pb_config.config_version = config.config_version
    return pb_config


class DeviceServiceGrpcServicer(device_pb2_grpc.DeviceServiceServicer):
    """gRPC handler implementation for wlan.device.v1.DeviceService."""

    def __init__(self, service: DeviceService) -> None:
        self._service = service

    def GetDeviceInfo(
        self,
        request: device_pb2.DeviceInfoRequest,
        context: grpc.ServicerContext,
    ) -> device_pb2.DeviceInfoResponse:
        try:
            identity = self._service.get_device_info()
        except DeviceIdentityMismatchError:
            logger.error("GetDeviceInfo failed due to identity mismatch or missing record.")
            context.abort(
                grpc.StatusCode.NOT_FOUND,
                "Device identity is missing or inconsistent.",
            )
        except PersistenceError:
            logger.error("GetDeviceInfo failed due to database error.")
            context.abort(grpc.StatusCode.INTERNAL, "Internal database error.")
        except Exception:
            logger.exception("Unexpected error in GetDeviceInfo.")
            context.abort(grpc.StatusCode.INTERNAL, "Internal device error.")

        return device_pb2.DeviceInfoResponse(
            device_id=identity.device_id,
            management_ip=identity.management_ip,
        )

    def ApplyConfiguration(
        self,
        request: device_pb2.ApplyConfigurationRequest,
        context: grpc.ServicerContext,
    ) -> device_pb2.ApplyConfigurationResponse:
        if not request.HasField("configuration"):
            logger.warning("ApplyConfiguration rejected: missing configuration payload.")
            context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                "configuration payload is required.",
            )

        pb_cfg = request.configuration
        if not pb_cfg.HasField("config_version"):
            logger.warning("ApplyConfiguration rejected: missing config_version.")
            context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                "config_version is required.",
            )

        fields = _extract_optional_fields(pb_cfg)
        try:
            result = self._service.apply_configuration(
                device_name=fields["device_name"],
                mac_address=fields["mac_address"],
                ssid=fields["ssid"],
                vlan_id=fields["vlan_id"],
                location=fields["location"],
                device_type=fields["device_type"],
                config_version=pb_cfg.config_version,
            )
        except InvalidConfigurationError as exc:
            logger.warning("ApplyConfiguration validation failed: %s", exc)
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(exc))
        except PersistenceError:
            logger.error("ApplyConfiguration failed due to database error.")
            context.abort(grpc.StatusCode.INTERNAL, "Internal persistence error.")
        except Exception:
            logger.exception("Unexpected error in ApplyConfiguration.")
            context.abort(grpc.StatusCode.INTERNAL, "Internal device error.")

        return device_pb2.ApplyConfigurationResponse(
            success=result.success,
            applied_version=result.applied_version,
            message=result.message,
        )

    def GetConfiguration(
        self,
        request: device_pb2.GetConfigurationRequest,
        context: grpc.ServicerContext,
    ) -> device_pb2.GetConfigurationResponse:
        try:
            config = self._service.get_configuration()
        except PersistenceError:
            logger.error("GetConfiguration failed due to database error.")
            context.abort(grpc.StatusCode.INTERNAL, "Internal database error.")
        except Exception:
            logger.exception("Unexpected error in GetConfiguration.")
            context.abort(grpc.StatusCode.INTERNAL, "Internal device error.")

        return device_pb2.GetConfigurationResponse(
            configuration=_to_proto_config(config),
            applied_version=config.config_version,
        )

    def Echo(
        self,
        request: device_pb2.EchoRequest,
        context: grpc.ServicerContext,
    ) -> device_pb2.EchoResponse:
        try:
            req_id, device_id, success, timestamp = self._service.echo(request.request_id)
        except InvalidConfigurationError as exc:
            logger.warning("Echo rejected invalid request: %s", exc)
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(exc))
        except Exception:
            logger.exception("Unexpected error in Echo.")
            context.abort(grpc.StatusCode.INTERNAL, "Internal device error.")

        return device_pb2.EchoResponse(
            request_id=req_id,
            device_id=device_id,
            success=success,
            timestamp=timestamp,
        )
