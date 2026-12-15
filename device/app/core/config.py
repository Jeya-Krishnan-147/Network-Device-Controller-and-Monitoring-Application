"""Environment-driven configuration for a simulated network device."""

from dataclasses import dataclass
import ipaddress
import os
from pathlib import Path

from device.app.core.exceptions import DeviceConfigError


DEFAULT_GRPC_PORT = 50051
DEFAULT_DATABASE_PATH = "data/device.db"
DEFAULT_LOG_LEVEL = "INFO"
DEFAULT_GRPC_MAX_WORKERS = 10


def _validate_ipv4(value: str) -> str:
    """Validate and normalize an IPv4 management address."""
    try:
        parsed = ipaddress.IPv4Address(value)
    except ipaddress.AddressValueError as exc:
        raise DeviceConfigError(
            f"MANAGEMENT_IP must be a valid IPv4 address; got {value!r}."
        ) from exc
    return str(parsed)


def _parse_int(name: str, raw_value: str, minimum: int, maximum: int) -> int:
    """Parse and range-check an integer environment variable."""
    try:
        parsed = int(raw_value)
    except ValueError as exc:
        raise DeviceConfigError(f"{name} must be an integer; got {raw_value!r}.") from exc
    if parsed < minimum or parsed > maximum:
        raise DeviceConfigError(
            f"{name} must be between {minimum} and {maximum}; got {parsed}."
        )
    return parsed


@dataclass(frozen=True)
class DeviceConfig:
    """Validated runtime configuration for a simulated network device."""

    device_id: str
    management_ip: str
    grpc_port: int = DEFAULT_GRPC_PORT
    database_path: Path = Path(DEFAULT_DATABASE_PATH)
    log_level: str = DEFAULT_LOG_LEVEL
    grpc_max_workers: int = DEFAULT_GRPC_MAX_WORKERS

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "DeviceConfig":
        """Load and validate configuration from environment variables."""
        source = os.environ if env is None else env

        device_id = source.get("DEVICE_ID", "").strip()
        if not device_id:
            raise DeviceConfigError("DEVICE_ID environment variable is required and cannot be empty.")

        raw_ip = source.get("MANAGEMENT_IP", "").strip()
        if not raw_ip:
            raise DeviceConfigError(
                "MANAGEMENT_IP environment variable is required and cannot be empty."
            )
        management_ip = _validate_ipv4(raw_ip)

        raw_port = source.get("GRPC_PORT", str(DEFAULT_GRPC_PORT)).strip()
        grpc_port = _parse_int("GRPC_PORT", raw_port, minimum=1, maximum=65535)

        raw_db_path = source.get("DEVICE_DATABASE_PATH", DEFAULT_DATABASE_PATH).strip()
        if not raw_db_path:
            raise DeviceConfigError("DEVICE_DATABASE_PATH cannot be empty when specified.")
        if raw_db_path == ":memory:" or raw_db_path.startswith("file::memory:"):
            raise DeviceConfigError(
                "In-memory SQLite databases are not permitted for normal device execution."
            )

        raw_workers = source.get("GRPC_MAX_WORKERS", str(DEFAULT_GRPC_MAX_WORKERS)).strip()
        grpc_max_workers = _parse_int("GRPC_MAX_WORKERS", raw_workers, minimum=1, maximum=256)

        log_level = source.get("LOG_LEVEL", DEFAULT_LOG_LEVEL).strip() or DEFAULT_LOG_LEVEL

        return cls(
            device_id=device_id,
            management_ip=management_ip,
            grpc_port=grpc_port,
            database_path=Path(raw_db_path),
            log_level=log_level,
            grpc_max_workers=grpc_max_workers,
        )
