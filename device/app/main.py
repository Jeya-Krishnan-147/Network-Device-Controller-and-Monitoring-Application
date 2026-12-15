"""Application entrypoint for a simulated network device container."""

import logging
import signal
import sys
import threading

from device.app.core.config import DeviceConfig
from device.app.core.exceptions import DeviceError
from device.app.core.logging import configure_logging
from device.app.grpc_server.server import DeviceGrpcServer
from device.app.models.device import DeviceIdentity
from device.app.repositories.sqlite_repository import SQLiteDeviceRepository
from device.app.services.device_service import DeviceService


def create_runtime(
    config: DeviceConfig | None = None,
) -> tuple[DeviceConfig, SQLiteDeviceRepository, DeviceService, DeviceGrpcServer]:
    """Initialize configuration, SQLite repository, service layer, and gRPC server."""
    resolved_config = config or DeviceConfig.from_env()
    configure_logging(resolved_config.log_level, device_id=resolved_config.device_id)
    logger = logging.getLogger("device.main")

    repository = SQLiteDeviceRepository(resolved_config.database_path)
    repository.initialize(
        DeviceIdentity(
            device_id=resolved_config.device_id,
            management_ip=resolved_config.management_ip,
        )
    )
    service = DeviceService(resolved_config, repository)
    server = DeviceGrpcServer(
        service,
        host="0.0.0.0",
        port=resolved_config.grpc_port,
        max_workers=resolved_config.grpc_max_workers,
    )
    logger.info(
        "Initialized simulated device id=%s management_ip=%s db=%s",
        resolved_config.device_id,
        resolved_config.management_ip,
        resolved_config.database_path,
    )
    return resolved_config, repository, service, server


def main() -> int:
    """Start the simulated device gRPC server and wait for shutdown signals."""
    try:
        config, repository, _, server = create_runtime()
    except DeviceError as exc:
        print(f"Device startup failed: {exc}", file=sys.stderr)
        return 1

    logger = logging.getLogger("device.main")
    stop_event = threading.Event()

    def _handle_signal(signum: int, _frame: object) -> None:
        logger.info("Received signal %s; initiating graceful shutdown.", signum)
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    try:
        bound_port = server.start()
        logger.info(
            "Device %s listening on 0.0.0.0:%s (management_ip=%s)",
            config.device_id,
            bound_port,
            config.management_ip,
        )
        while not stop_event.is_set():
            stop_event.wait(timeout=1.0)
    except Exception:
        logger.exception("Unhandled error in device main loop.")
        return 1
    finally:
        server.stop(grace=5.0)
        repository.close()
        logger.info("Device %s shutdown complete.", config.device_id)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
