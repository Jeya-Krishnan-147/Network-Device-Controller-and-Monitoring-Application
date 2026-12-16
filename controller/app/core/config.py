"""Environment-driven configuration for the WLAN device controller."""

from dataclasses import dataclass
import os
from pathlib import Path

from controller.app.core.exceptions import ControllerConfigError


DEFAULT_DATABASE_PATH = "data/controller.db"
DEFAULT_GRPC_TIMEOUT_SECONDS = 5.0
DEFAULT_LOG_LEVEL = "INFO"
DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 8000
DEFAULT_DEVICE_GRPC_PORT = 50051
DEFAULT_HEALTH_CHECK_INTERVAL_SECONDS = 60.0
DEFAULT_HEALTH_CHECK_FAILURE_THRESHOLD = 2
DEFAULT_CORS_ORIGINS: tuple[str, ...] = ()


def _parse_int(name: str, raw_value: str, minimum: int, maximum: int) -> int:
    try:
        parsed = int(raw_value)
    except ValueError as exc:
        raise ControllerConfigError(f"{name} must be an integer; got {raw_value!r}.") from exc
    if parsed < minimum or parsed > maximum:
        raise ControllerConfigError(
            f"{name} must be between {minimum} and {maximum}; got {parsed}."
        )
    return parsed


def _parse_positive_float(name: str, raw_value: str) -> float:
    try:
        parsed = float(raw_value)
    except ValueError as exc:
        raise ControllerConfigError(f"{name} must be a number; got {raw_value!r}.") from exc
    if parsed <= 0:
        raise ControllerConfigError(f"{name} must be greater than 0; got {parsed}.")
    return parsed


@dataclass(frozen=True)
class ControllerConfig:
    """Validated runtime configuration for the FastAPI controller."""

    database_path: Path = Path(DEFAULT_DATABASE_PATH)
    grpc_timeout_seconds: float = DEFAULT_GRPC_TIMEOUT_SECONDS
    log_level: str = DEFAULT_LOG_LEVEL
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    device_grpc_port: int = DEFAULT_DEVICE_GRPC_PORT
    health_check_interval_seconds: float = DEFAULT_HEALTH_CHECK_INTERVAL_SECONDS
    health_check_failure_threshold: int = DEFAULT_HEALTH_CHECK_FAILURE_THRESHOLD
    cors_origins: tuple[str, ...] = DEFAULT_CORS_ORIGINS

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "ControllerConfig":
        """Load and validate controller configuration from environment variables."""
        source = os.environ if env is None else env

        raw_db_path = source.get("CONTROLLER_DATABASE_PATH", DEFAULT_DATABASE_PATH).strip()
        if not raw_db_path:
            raise ControllerConfigError("CONTROLLER_DATABASE_PATH cannot be empty.")
        if raw_db_path == ":memory:" or raw_db_path.startswith("file::memory:"):
            raise ControllerConfigError(
                "In-memory SQLite databases are not permitted for normal controller execution."
            )

        raw_timeout = source.get(
            "GRPC_TIMEOUT_SECONDS", str(DEFAULT_GRPC_TIMEOUT_SECONDS)
        ).strip()
        grpc_timeout_seconds = _parse_positive_float("GRPC_TIMEOUT_SECONDS", raw_timeout)

        log_level = (
            source.get("CONTROLLER_LOG_LEVEL", DEFAULT_LOG_LEVEL).strip() or DEFAULT_LOG_LEVEL
        )
        host = source.get("CONTROLLER_HOST", DEFAULT_HOST).strip() or DEFAULT_HOST

        raw_port = source.get("CONTROLLER_PORT", str(DEFAULT_PORT)).strip()
        port = _parse_int("CONTROLLER_PORT", raw_port, minimum=1, maximum=65535)

        raw_device_port = source.get(
            "DEVICE_GRPC_PORT", str(DEFAULT_DEVICE_GRPC_PORT)
        ).strip()
        device_grpc_port = _parse_int(
            "DEVICE_GRPC_PORT", raw_device_port, minimum=1, maximum=65535
        )

        raw_interval = source.get(
            "HEALTH_CHECK_INTERVAL_SECONDS",
            str(DEFAULT_HEALTH_CHECK_INTERVAL_SECONDS),
        ).strip()
        health_check_interval_seconds = _parse_positive_float(
            "HEALTH_CHECK_INTERVAL_SECONDS", raw_interval
        )

        raw_threshold = source.get(
            "HEALTH_CHECK_FAILURE_THRESHOLD",
            str(DEFAULT_HEALTH_CHECK_FAILURE_THRESHOLD),
        ).strip()
        health_check_failure_threshold = _parse_int(
            "HEALTH_CHECK_FAILURE_THRESHOLD", raw_threshold, minimum=1, maximum=100
        )

        raw_cors_origins = source.get("CORS_ORIGINS", "")
        cors_origins = tuple(
            origin.strip()
            for origin in raw_cors_origins.split(",")
            if origin.strip()
        )
        if "*" in cors_origins:
            raise ControllerConfigError(
                "Wildcard '*' is not permitted in CORS_ORIGINS; specify explicit origins."
            )

        return cls(
            database_path=Path(raw_db_path),
            grpc_timeout_seconds=grpc_timeout_seconds,
            log_level=log_level,
            host=host,
            port=port,
            device_grpc_port=device_grpc_port,
            health_check_interval_seconds=health_check_interval_seconds,
            health_check_failure_threshold=health_check_failure_threshold,
            cors_origins=cors_origins,
        )
