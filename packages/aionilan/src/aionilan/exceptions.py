"""Exceptions raised by aionilan.

``str(err)`` of every exception is a short, human-readable reason that can be shown
to users.
"""

from __future__ import annotations

from typing import Final

_MODBUS_EXCEPTION_NAMES: Final[dict[int, str]] = {
    1: "Illegal function",
    2: "Illegal data address",
    3: "Illegal data value",
    4: "Server device failure",
    5: "Acknowledge",
    6: "Server device busy",
    7: "Negative acknowledge",
    8: "Memory parity error",
    10: "Gateway path unavailable",
    11: "Gateway target device failed to respond",
}


class NilanError(Exception):
    """Base class for every error raised by aionilan."""


class NilanConnectionError(NilanError):
    """No usable connection; the transport has dropped its socket.

    Raised when the client is not connected, connecting failed, the socket failed or
    reached EOF, the client is closed, or a request was made inside the reconnect
    delay.
    """


class NilanTimeoutError(NilanConnectionError, TimeoutError):
    """Connecting or a request/response exchange exceeded its timeout.

    The socket was dropped.
    """


class NilanProtocolError(NilanConnectionError):
    """A malformed or mismatched response frame; the socket was dropped.

    Covers the protocol identifier, transaction identifier, unit identifier, function
    code, byte count and echoed address. The stream can no longer be trusted.
    """


class ModbusExceptionResponse(NilanError):  # noqa: N818
    """The controller answered with a Modbus exception; the connection stays open."""

    function_code: int
    exception_code: int

    def __init__(self, function_code: int, exception_code: int) -> None:
        """Store the request function code (3 or 6) and the Modbus exception code."""
        name = _MODBUS_EXCEPTION_NAMES.get(exception_code, "Unknown exception code")
        super().__init__(f"Modbus exception {exception_code}: {name}.")
        self.function_code = function_code
        self.exception_code = exception_code


class NilanWriteError(NilanError):
    """A write echo carried the right address but a different value.

    Port of the plugin's "Setting value failed." (Modbus:461-463). The connection
    stays open.
    """

    address: int
    requested: int
    echoed: int

    def __init__(self, address: int, requested: int, echoed: int) -> None:
        """Store the register address, the value written and the value echoed."""
        super().__init__("Setting value failed.")
        self.address = address
        self.requested = requested
        self.echoed = echoed


class InvalidRegisterValueError(NilanError):
    """A required register held a value outside its documented range.

    Also raised when a multi-register read returned the wrong number of registers.
    The connection stays open.
    """

    register: int
    value: int | None

    def __init__(self, register: int, value: int | None, message: str) -> None:
        """Store the register address, the offending value and the message.

        `value` is None when the wrong number of registers was returned.
        """
        super().__init__(message)
        self.register = register
        self.value = value


class NilanValueError(NilanError, ValueError):
    """The caller passed an argument outside the accepted range.

    Raised before any I/O.
    """
