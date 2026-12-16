"""Asynchronous periodic gRPC Echo health monitoring and auto re-sync service."""

import asyncio
import logging

from controller.app.core.exceptions import DeviceCommunicationError
from controller.app.grpc.device_client import GrpcDeviceClient
from controller.app.models.controller import (
    DeviceMonitoringTarget,
    HEALTH_STATUS_OFFLINE,
    HEALTH_STATUS_ONLINE,
    SYNC_STATUS_OUT_OF_SYNC,
    SYNC_STATUS_PENDING,
)
from controller.app.repositories.device_repository import DeviceRepository
from controller.app.services.configuration_service import ConfigurationService


logger = logging.getLogger("controller.monitoring")


class HealthMonitorService:
    """Monitors registered devices via periodic gRPC Echo and triggers recovery re-sync."""

    def __init__(
        self,
        *,
        device_repository: DeviceRepository,
        configuration_service: ConfigurationService,
        grpc_client: GrpcDeviceClient,
        interval_seconds: float = 60.0,
        failure_threshold: int = 2,
    ) -> None:
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be greater than 0.")
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be at least 1.")

        self._device_repo = device_repository
        self._config_service = configuration_service
        self._grpc_client = grpc_client
        self._interval_seconds = float(interval_seconds)
        self._failure_threshold = int(failure_threshold)

        self._failure_counts: dict[int, int] = {}
        self._cycle_lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None
        self._stop_event: asyncio.Event | None = None
        self._cycles_completed = 0

    @property
    def is_running(self) -> bool:
        """Return True when the background monitoring task is active."""
        return self._task is not None and not self._task.done()

    @property
    def cycles_completed(self) -> int:
        """Return total number of completed monitoring cycles."""
        return self._cycles_completed

    def get_failure_count(self, device_record_id: int) -> int:
        """Return the current in-memory consecutive failure count for a device."""
        return self._failure_counts.get(device_record_id, 0)

    async def start(self) -> None:
        """Start the single background monitoring loop if not already running."""
        if self.is_running:
            logger.debug("Health monitoring service is already running; skipping duplicate start.")
            return

        self._stop_event = asyncio.Event()
        self._task = asyncio.create_task(
            self._run_loop(),
            name="controller-health-monitor",
        )
        logger.info(
            "Health monitoring service started (interval=%.2fs, timeout=%.2fs, failure_threshold=%s)",
            self._interval_seconds,
            self._grpc_client.timeout_seconds,
            self._failure_threshold,
        )

    async def stop(self) -> None:
        """Stop the background monitoring task gracefully and await cleanup."""
        if self._stop_event is not None:
            self._stop_event.set()

        task = self._task
        self._task = None
        if task is not None:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

        logger.info("Health monitoring service stopped.")

    async def _run_loop(self) -> None:
        stop_event = self._stop_event
        if stop_event is None:
            return

        try:
            while not stop_event.is_set():
                try:
                    await asyncio.wait_for(
                        stop_event.wait(),
                        timeout=self._interval_seconds,
                    )
                    break
                except asyncio.TimeoutError:
                    pass

                if stop_event.is_set():
                    break

                try:
                    await self.run_cycle()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("Unexpected error during monitoring cycle; continuing.")
        except asyncio.CancelledError:
            logger.debug("Health monitoring loop cancelled.")
            raise

    async def run_cycle(self) -> None:
        """Execute one non-overlapping monitoring pass across all registered devices."""
        if self._cycle_lock.locked():
            logger.debug("Previous monitoring cycle is still running; skipping overlapping cycle.")
            return

        async with self._cycle_lock:
            targets = await asyncio.to_thread(self._device_repo.list_devices_for_monitoring)
            logger.info("Starting health monitoring cycle for %s device(s).", len(targets))

            active_ids = {target.id for target in targets}
            for stale_id in list(self._failure_counts.keys()):
                if stale_id not in active_ids:
                    self._failure_counts.pop(stale_id, None)

            if targets:
                await asyncio.gather(
                    *(self._check_device_safely(target) for target in targets),
                    return_exceptions=True,
                )

            self._cycles_completed += 1

    async def _check_device_safely(self, target: DeviceMonitoringTarget) -> None:
        """Monitor one device independently without allowing exceptions to propagate."""
        try:
            await self._check_device(target)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception(
                "Unexpected exception while monitoring device %s (%s).",
                target.device_id,
                target.management_ip,
            )

    async def _check_device(self, target: DeviceMonitoringTarget) -> None:
        failure_reason: str | None = None
        try:
            echo_result = await asyncio.to_thread(
                self._grpc_client.echo,
                target.management_ip,
            )
            if not echo_result.success:
                failure_reason = "Device Echo returned success=False."
        except DeviceCommunicationError as exc:
            failure_reason = str(exc)
        except Exception as exc:
            failure_reason = f"Unexpected error during Echo: {exc}"

        if failure_reason is not None:
            await self._handle_failure(target, failure_reason)
            return

        await self._handle_success(target)

    async def _handle_failure(self, target: DeviceMonitoringTarget, reason: str) -> None:
        failure_count = self._failure_counts.get(target.id, 0) + 1
        self._failure_counts[target.id] = failure_count
        logger.warning(
            "Health check failed for device %s (%s): consecutive_failures=%s/%s reason=%s",
            target.device_id,
            target.management_ip,
            failure_count,
            self._failure_threshold,
            reason,
        )

        if failure_count < self._failure_threshold:
            return

        if target.health_status == HEALTH_STATUS_OFFLINE:
            return

        transition = await asyncio.to_thread(
            self._device_repo.record_health_status_transition,
            target.id,
            HEALTH_STATUS_OFFLINE,
            f"{failure_count} consecutive Echo failures ({reason})",
        )
        if transition is not None and transition.changed:
            logger.warning(
                "Device %s (%s) transitioned %s -> %s",
                target.device_id,
                target.management_ip,
                transition.previous_status,
                transition.new_status,
            )

    async def _handle_success(self, target: DeviceMonitoringTarget) -> None:
        self._failure_counts[target.id] = 0
        logger.info(
            "Health check succeeded for device %s (%s).",
            target.device_id,
            target.management_ip,
        )

        if target.health_status != HEALTH_STATUS_ONLINE:
            transition = await asyncio.to_thread(
                self._device_repo.record_health_status_transition,
                target.id,
                HEALTH_STATUS_ONLINE,
                "Echo health check succeeded",
            )
            if transition is not None and transition.changed:
                if transition.previous_status == HEALTH_STATUS_OFFLINE:
                    logger.info(
                        "Device %s (%s) recovered: %s -> %s",
                        target.device_id,
                        target.management_ip,
                        transition.previous_status,
                        transition.new_status,
                    )
                else:
                    logger.info(
                        "Device %s (%s) transitioned %s -> %s",
                        target.device_id,
                        target.management_ip,
                        transition.previous_status,
                        transition.new_status,
                    )

        if (
            target.sync_status in (SYNC_STATUS_OUT_OF_SYNC, SYNC_STATUS_PENDING)
            and target.config_version > 0
        ):
            try:
                outcome = await asyncio.to_thread(
                    self._config_service.resynchronize_device,
                    target.id,
                )
                if outcome is not None:
                    if outcome.applied:
                        logger.info(
                            "Automatic re-synchronization succeeded for device %s (version=%s, status=%s)",
                            target.device_id,
                            outcome.configuration.config_version,
                            outcome.sync_state.sync_status,
                        )
                    else:
                        logger.warning(
                            "Automatic re-synchronization did not complete for device %s (version=%s, status=%s): %s",
                            target.device_id,
                            outcome.configuration.config_version,
                            outcome.sync_state.sync_status,
                            outcome.message,
                        )
            except Exception:
                logger.exception(
                    "Unexpected error during automatic re-synchronization for device %s (%s).",
                    target.device_id,
                    target.management_ip,
                )
