"""Logging setup for the simulated network device."""

import logging
import sys


def configure_logging(level: str = "INFO", device_id: str | None = None) -> logging.Logger:
    """Configure structured standard-output logging for the device process."""
    resolved_level = getattr(logging, level.upper(), None)
    if not isinstance(resolved_level, int):
        resolved_level = logging.INFO

    prefix = f"[{device_id}] " if device_id else ""
    log_format = f"%(asctime)s | %(levelname)s | {prefix}%(name)s | %(message)s"

    root_logger = logging.getLogger("device")
    root_logger.setLevel(resolved_level)
    root_logger.propagate = False

    if not root_logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter(log_format))
        root_logger.addHandler(handler)
    else:
        for handler in root_logger.handlers:
            handler.setFormatter(logging.Formatter(log_format))

    return root_logger
