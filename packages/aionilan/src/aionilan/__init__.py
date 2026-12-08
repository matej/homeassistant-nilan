"""Async client for Nilan CTS 700 controllers over Modbus TCP.

This package holds the shared Modbus TCP transport and the exceptions. The CTS 700
(2015 register map) device, data model and schedule logic are in ``aionilan.cts700``.
"""

from importlib.metadata import PackageNotFoundError, version

from .exceptions import (
    InvalidRegisterValueError,
    ModbusExceptionResponse,
    NilanConnectionError,
    NilanError,
    NilanProtocolError,
    NilanTimeoutError,
    NilanValueError,
    NilanWriteError,
)
from .modbus import (
    DEFAULT_PORT,
    DEFAULT_RECONNECT_DELAY,
    DEFAULT_TIMEOUT,
    DEFAULT_UNIT_ID,
    ModbusTcpClient,
    ModbusTransport,
)

try:
    __version__ = version("aionilan")
except PackageNotFoundError:  # pragma: no cover - only without installed metadata
    __version__ = "0.0.0"

__all__ = [
    "DEFAULT_PORT",
    "DEFAULT_RECONNECT_DELAY",
    "DEFAULT_TIMEOUT",
    "DEFAULT_UNIT_ID",
    "InvalidRegisterValueError",
    "ModbusExceptionResponse",
    "ModbusTcpClient",
    "ModbusTransport",
    "NilanConnectionError",
    "NilanError",
    "NilanProtocolError",
    "NilanTimeoutError",
    "NilanValueError",
    "NilanWriteError",
    "__version__",
]
