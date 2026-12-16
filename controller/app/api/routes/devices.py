"""REST routes for device onboarding, listing, inspection, metadata updates, and removal."""

from fastapi import APIRouter, Depends, status

from controller.app.api.dependencies import get_device_service, to_device_detail_response
from controller.app.schemas.device import (
    DeviceCreateRequest,
    DeviceDeleteResponse,
    DeviceDetailResponse,
    DeviceHistoryResponse,
    DeviceListItemResponse,
    DeviceMetadataUpdateRequest,
    DeviceStatusHistoryItemResponse,
)
from controller.app.services.device_service import DeviceService


router = APIRouter(prefix="/api/devices", tags=["Devices"])


@router.post(
    "",
    response_model=DeviceDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a simulated network device",
)
def register_device(
    payload: DeviceCreateRequest,
    service: DeviceService = Depends(get_device_service),
) -> DeviceDetailResponse:
    detail = service.register_device(payload.management_ip)
    return to_device_detail_response(detail)


@router.get(
    "",
    response_model=list[DeviceListItemResponse],
    summary="List all registered devices",
)
def list_devices(
    service: DeviceService = Depends(get_device_service),
) -> list[DeviceListItemResponse]:
    items = service.list_devices()
    return [
        DeviceListItemResponse(
            id=item.id,
            device_id=item.device_id,
            management_ip=item.management_ip,
            health_status=item.health_status,
            sync_status=item.sync_status,
            created_at=item.created_at,
            updated_at=item.updated_at,
        )
        for item in items
    ]


@router.get(
    "/{device_record_id}",
    response_model=DeviceDetailResponse,
    summary="Get device details and desired configuration",
)
def get_device(
    device_record_id: int,
    service: DeviceService = Depends(get_device_service),
) -> DeviceDetailResponse:
    detail = service.get_device(device_record_id)
    return to_device_detail_response(detail)


@router.put(
    "/{device_record_id}",
    response_model=DeviceDetailResponse,
    summary="Update allowed non-identity device metadata",
)
def update_device_metadata(
    device_record_id: int,
    _payload: DeviceMetadataUpdateRequest,
    service: DeviceService = Depends(get_device_service),
) -> DeviceDetailResponse:
    detail = service.update_device_metadata(device_record_id)
    return to_device_detail_response(detail)


@router.delete(
    "/{device_record_id}",
    response_model=DeviceDeleteResponse,
    summary="Remove a device from controller management",
)
def delete_device(
    device_record_id: int,
    service: DeviceService = Depends(get_device_service),
) -> DeviceDeleteResponse:
    device_id = service.delete_device(device_record_id)
    return DeviceDeleteResponse(
        deleted=True,
        id=device_record_id,
        device_id=device_id,
    )


@router.get(
    "/{device_record_id}/history",
    response_model=DeviceHistoryResponse,
    summary="Get device health status transition history",
)
def get_device_history(
    device_record_id: int,
    service: DeviceService = Depends(get_device_service),
) -> DeviceHistoryResponse:
    device, transitions = service.get_device_history(device_record_id)
    return DeviceHistoryResponse(
        device_record_id=device.id,
        device_id=device.device_id,
        history=[
            DeviceStatusHistoryItemResponse(
                previous_status=item.previous_status or "",
                new_status=item.status,
                timestamp=item.changed_at,
                reason=item.reason,
            )
            for item in transitions
        ],
    )
