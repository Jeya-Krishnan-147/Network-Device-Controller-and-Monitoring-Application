"""Application-level exceptions for the WLAN controller."""


class ControllerError(Exception):
    """Base exception for controller domain, gRPC, and database errors."""


class ControllerConfigError(ControllerError):
    """Raised when controller environment configuration is invalid."""


class InvalidInputError(ControllerError):
    """Raised when incoming request data fails domain validation."""


class DeviceNotFoundError(ControllerError):
    """Raised when a requested device record does not exist."""


class DuplicateDeviceError(ControllerError):
    """Raised when management_ip or device_id is already registered."""


class DeviceCommunicationError(ControllerError):
    """Raised when gRPC communication with a device fails or times out."""

    def __init__(
        self,
        message: str,
        *,
        sync_status: str | None = None,
        config_version: int | None = None,
    ) -> None:
        super().__init__(message)
        self.sync_status = sync_status
        self.config_version = config_version


class DeviceIdentityMismatchError(ControllerError):
    """Raised when a device reports an identity inconsistent with its registration IP."""


class DatabaseError(ControllerError):
    """Raised when a controller SQLite persistence operation fails."""
