"""FastAPI application factory and entrypoint for the WLAN device controller."""

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from controller.app.api.routes.configurations import router as configurations_router
from controller.app.api.routes.devices import router as devices_router
from controller.app.api.routes.summary import router as summary_router
from controller.app.core.config import ControllerConfig
from controller.app.core.database import ControllerDatabase
from controller.app.core.exceptions import (
    DatabaseError,
    DeviceCommunicationError,
    DeviceIdentityMismatchError,
    DeviceNotFoundError,
    DuplicateDeviceError,
    InvalidInputError,
)
from controller.app.core.logging import configure_logging
from controller.app.grpc.device_client import GrpcDeviceClient
from controller.app.monitoring.health_monitor import HealthMonitorService
from controller.app.repositories.configuration_repository import ConfigurationRepository
from controller.app.repositories.device_repository import DeviceRepository
from controller.app.services.configuration_service import ConfigurationService
from controller.app.services.device_service import DeviceService


def _register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(InvalidInputError)
    async def _handle_invalid_input(_request: Request, exc: InvalidInputError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": str(exc)},
        )

    @app.exception_handler(DeviceNotFoundError)
    async def _handle_not_found(_request: Request, exc: DeviceNotFoundError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"detail": str(exc)},
        )

    @app.exception_handler(DuplicateDeviceError)
    async def _handle_duplicate(_request: Request, exc: DuplicateDeviceError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": str(exc)},
        )

    @app.exception_handler(DeviceIdentityMismatchError)
    async def _handle_identity_mismatch(
        _request: Request,
        exc: DeviceIdentityMismatchError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={"detail": str(exc)},
        )

    @app.exception_handler(DeviceCommunicationError)
    async def _handle_comm_error(
        _request: Request,
        exc: DeviceCommunicationError,
    ) -> JSONResponse:
        payload: dict[str, object] = {"detail": str(exc)}
        if exc.sync_status is not None:
            payload["sync_status"] = exc.sync_status
        if exc.config_version is not None:
            payload["config_version"] = exc.config_version
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content=payload,
        )

    @app.exception_handler(DatabaseError)
    async def _handle_database_error(_request: Request, exc: DatabaseError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": str(exc)},
        )


def create_app(config: ControllerConfig | None = None) -> FastAPI:
    """Build and configure the FastAPI controller application."""
    startup_config = config or ControllerConfig.from_env()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        resolved_config = startup_config
        configure_logging(resolved_config.log_level)
        logger = logging.getLogger("controller.main")

        database = ControllerDatabase(resolved_config.database_path)
        database.initialize()

        device_repo = DeviceRepository(database)
        config_repo = ConfigurationRepository(database)
        grpc_client = GrpcDeviceClient(
            default_port=resolved_config.device_grpc_port,
            timeout_seconds=resolved_config.grpc_timeout_seconds,
        )

        configuration_service = ConfigurationService(
            device_repo,
            config_repo,
            grpc_client,
        )
        health_monitor = HealthMonitorService(
            device_repository=device_repo,
            configuration_service=configuration_service,
            grpc_client=grpc_client,
            interval_seconds=resolved_config.health_check_interval_seconds,
            failure_threshold=resolved_config.health_check_failure_threshold,
        )

        application.state.config = resolved_config
        application.state.database = database
        application.state.device_service = DeviceService(device_repo, grpc_client)
        application.state.configuration_service = configuration_service
        application.state.health_monitor = health_monitor

        await health_monitor.start()

        logger.info(
            "Controller initialized (db=%s, device_grpc_port=%s, grpc_timeout=%.1fs, monitor_interval=%.1fs, failure_threshold=%s)",
            resolved_config.database_path,
            resolved_config.device_grpc_port,
            resolved_config.grpc_timeout_seconds,
            resolved_config.health_check_interval_seconds,
            resolved_config.health_check_failure_threshold,
        )
        try:
            yield
        finally:
            await health_monitor.stop()
            database.close()
            logger.info("Controller shutdown complete.")

    application = FastAPI(
        title="Network Device Controller API",
        description="Central FastAPI controller managing simulated WLAN devices over gRPC.",
        version="0.4.0",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(startup_config.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "Accept"],
    )

    _register_exception_handlers(application)

    @application.get("/healthz", tags=["Health"], summary="Controller health check")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    application.include_router(devices_router)
    application.include_router(configurations_router)
    application.include_router(summary_router)

    return application


app = create_app()
