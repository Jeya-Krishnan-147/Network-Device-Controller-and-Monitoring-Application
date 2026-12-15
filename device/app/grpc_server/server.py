"""gRPC server lifecycle manager for the simulated network device."""

from concurrent.futures import ThreadPoolExecutor
import logging

import grpc

from device.app.grpc_server.servicer import DeviceServiceGrpcServicer
from device.app.services.device_service import DeviceService
from shared.proto import device_pb2_grpc


logger = logging.getLogger("device.grpc_server")


class DeviceGrpcServer:
    """Manages gRPC server thread pool, port binding, startup, and graceful shutdown."""

    def __init__(
        self,
        service: DeviceService,
        *,
        host: str = "0.0.0.0",
        port: int = 50051,
        max_workers: int = 10,
    ) -> None:
        self._service = service
        self._host = host
        self._port = port
        self._max_workers = max_workers
        self._server: grpc.Server | None = None
        self._bound_port: int | None = None

    @property
    def bound_port(self) -> int | None:
        """Return the TCP port the server is bound to, or None if not started."""
        return self._bound_port

    def start(self) -> int:
        """Bind to the configured address/port and start serving gRPC requests."""
        if self._server is not None:
            raise RuntimeError("gRPC server is already running.")

        server = grpc.server(ThreadPoolExecutor(max_workers=self._max_workers))
        device_pb2_grpc.add_DeviceServiceServicer_to_server(
            DeviceServiceGrpcServicer(self._service),
            server,
        )
        bind_target = f"{self._host}:{self._port}"
        bound_port = server.add_insecure_port(bind_target)
        if bound_port == 0:
            raise RuntimeError(f"Failed to bind gRPC server to {bind_target}.")

        server.start()
        self._server = server
        self._bound_port = bound_port
        logger.info("gRPC server started on %s:%s", self._host, bound_port)
        return bound_port

    def stop(self, grace: float = 5.0) -> None:
        """Gracefully shut down the gRPC server, allowing in-flight RPCs to finish."""
        if self._server is None:
            return
        logger.info("Stopping gRPC server (grace=%.1fs)...", grace)
        stop_event = self._server.stop(grace)
        stop_event.wait(timeout=grace + 1.0)
        self._server = None
        self._bound_port = None
        logger.info("gRPC server stopped cleanly.")

    def wait_for_termination(self, timeout: float | None = None) -> bool:
        """Block until the server terminates or timeout elapses."""
        if self._server is None:
            return True
        return bool(self._server.wait_for_termination(timeout=timeout))
