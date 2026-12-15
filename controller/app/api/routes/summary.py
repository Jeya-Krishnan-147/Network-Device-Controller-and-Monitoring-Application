"""REST route for controller dashboard summary metrics."""

from fastapi import APIRouter, Depends

from controller.app.api.dependencies import get_device_service
from controller.app.schemas.device import DeviceSummaryResponse
from controller.app.services.device_service import DeviceService


router = APIRouter(prefix="/api", tags=["Summary"])


@router.get(
    "/summary",
    response_model=DeviceSummaryResponse,
    summary="Get aggregated device health and synchronization summary",
)
def get_summary(
    service: DeviceService = Depends(get_device_service),
) -> DeviceSummaryResponse:
    summary = service.get_summary()
    return DeviceSummaryResponse(
        total_devices=summary.total_devices,
        online_devices=summary.online_devices,
        offline_devices=summary.offline_devices,
        unknown_devices=summary.unknown_devices,
        in_sync_devices=summary.in_sync_devices,
        out_of_sync_devices=summary.out_of_sync_devices,
        pending_devices=summary.pending_devices,
    )
