"""REST routes for managing controller desired configuration and device sync."""

from fastapi import APIRouter, Depends

from controller.app.api.dependencies import (
    get_configuration_service,
    to_desired_config_payload,
    to_device_applied_config_payload,
)
from controller.app.schemas.configuration import (
    ConfigurationUpdateRequest,
    ConfigurationUpdateResponse,
    DesiredConfigurationResponse,
)
from controller.app.services.configuration_service import ConfigurationService


router = APIRouter(prefix="/api/devices", tags=["Configurations"])


@router.get(
    "/{device_record_id}/config",
    response_model=DesiredConfigurationResponse,
    summary="Get controller desired configuration and live device configuration",
)
def get_desired_configuration(
    device_record_id: int,
    service: ConfigurationService = Depends(get_configuration_service),
) -> DesiredConfigurationResponse:
    view = service.get_desired_configuration(device_record_id)
    return DesiredConfigurationResponse(
        device_record_id=view.device_record_id,
        device_id=view.device_id,
        controller_configuration=to_desired_config_payload(view.controller_configuration),
        device_configuration=(
            to_device_applied_config_payload(view.device_configuration)
            if view.device_configuration is not None
            else None
        ),
        device_reachable=view.device_reachable,
        sync_status=view.sync_state.sync_status,
        last_sync_attempt=view.sync_state.last_sync_attempt,
        last_successful_sync=view.sync_state.last_successful_sync,
        last_error=view.sync_state.last_error,
    )


@router.put(
    "/{device_record_id}/config",
    response_model=ConfigurationUpdateResponse,
    summary="Update desired configuration and push to device over gRPC",
)
def update_desired_configuration(
    device_record_id: int,
    payload: ConfigurationUpdateRequest,
    service: ConfigurationService = Depends(get_configuration_service),
) -> ConfigurationUpdateResponse:
    updates = {
        field_name: getattr(payload, field_name)
        for field_name in payload.model_fields_set
    }
    outcome = service.update_desired_configuration(device_record_id, updates)
    return ConfigurationUpdateResponse(
        device_record_id=outcome.device_record_id,
        device_id=outcome.device_id,
        configuration=to_desired_config_payload(outcome.configuration),
        config_version=outcome.configuration.config_version,
        sync_status=outcome.sync_state.sync_status,
        applied=outcome.applied,
        applied_version=outcome.applied_version,
        message=outcome.message,
    )
