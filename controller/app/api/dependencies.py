"""FastAPI dependency providers and response mappers."""

from fastapi import Request

from controller.app.grpc.device_client import RemoteDeviceConfiguration
from controller.app.models.controller import DeviceConfigurationRecord, DeviceDetailRecord
from controller.app.schemas.configuration import (
    DesiredConfigurationPayload,
    DeviceAppliedConfigurationPayload,
)
from controller.app.schemas.device import DeviceDetailResponse, DeviceSyncStateResponse
from controller.app.services.configuration_service import ConfigurationService
from controller.app.services.device_service import DeviceService


def get_device_service(request: Request) -> DeviceService:
    """Resolve DeviceService from FastAPI application state."""
    return request.app.state.device_service


def get_configuration_service(request: Request) -> ConfigurationService:
    """Resolve ConfigurationService from FastAPI application state."""
    return request.app.state.configuration_service


def to_desired_config_payload(cfg: DeviceConfigurationRecord) -> DesiredConfigurationPayload:
    """Map internal configuration dataclass to Pydantic schema."""
    return DesiredConfigurationPayload(
        device_name=cfg.device_name,
        mac_address=cfg.mac_address,
        ssid=cfg.ssid,
        vlan_id=cfg.vlan_id,
        location=cfg.location,
        device_type=cfg.device_type,
        config_version=cfg.config_version,
        last_config_update=cfg.last_config_update,
    )


def to_device_applied_config_payload(
    cfg: RemoteDeviceConfiguration,
) -> DeviceAppliedConfigurationPayload:
    """Map live device gRPC configuration response to Pydantic schema."""
    resolved_version = (
        cfg.applied_version if cfg.applied_version is not None else cfg.config_version
    )
    return DeviceAppliedConfigurationPayload(
        device_name=cfg.device_name,
        mac_address=cfg.mac_address,
        ssid=cfg.ssid,
        vlan_id=cfg.vlan_id,
        location=cfg.location,
        device_type=cfg.device_type,
        config_version=resolved_version,
    )


def to_device_detail_response(detail: DeviceDetailRecord) -> DeviceDetailResponse:
    """Map internal DeviceDetailRecord to DeviceDetailResponse."""
    return DeviceDetailResponse(
        id=detail.device.id,
        device_id=detail.device.device_id,
        management_ip=detail.device.management_ip,
        health_status=detail.health_status,
        sync_state=DeviceSyncStateResponse(
            sync_status=detail.sync_state.sync_status,
            last_sync_attempt=detail.sync_state.last_sync_attempt,
            last_successful_sync=detail.sync_state.last_successful_sync,
            last_error=detail.sync_state.last_error,
        ),
        desired_configuration=to_desired_config_payload(detail.configuration),
        created_at=detail.device.created_at,
        updated_at=detail.device.updated_at,
    )
