"""Custom exceptions for the simulated network device service."""


class DeviceError(Exception):
    """Base exception for simulated device domain and infrastructure errors."""


class DeviceConfigError(DeviceError):
    """Raised when required device environment configuration is missing or invalid."""


class DeviceIdentityMismatchError(DeviceError):
    """Raised when the persisted device identity conflicts with runtime configuration."""


class InvalidConfigurationError(DeviceError):
    """Raised when an incoming configuration payload fails validation."""


class PersistenceError(DeviceError):
    """Raised when a SQLite database operation fails."""
