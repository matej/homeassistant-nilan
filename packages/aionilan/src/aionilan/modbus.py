"""Dependency-free asyncio Modbus TCP client (function codes 3 and 6 only)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import socket
import struct
from typing import Final, Protocol, runtime_checkable

from .exceptions import (
    ModbusExceptionResponse,
    NilanConnectionError,
    NilanProtocolError,
    NilanTimeoutError,
    NilanValueError,
    NilanWriteError,
)

_LOGGER = logging.getLogger(__name__)

DEFAULT_PORT: Final = 502
DEFAULT_UNIT_ID: Final = 1
DEFAULT_TIMEOUT: Final = 5.0  # seconds, per exchange and for connecting
DEFAULT_RECONNECT_DELAY: Final = 10.0  # seconds from a drop to the next connect

_READ_HOLDING_REGISTERS: Final = 3
_WRITE_SINGLE_REGISTER: Final = 6
_EXCEPTION_FLAG: Final = 0x80
_MAX_READ_COUNT: Final = 125
_MAX_UINT16: Final = 0xFFFF
# The plugin's modbus-serial wraps at 256 too; no controller has seen a higher one.
_MAX_TRANSACTION_ID: Final = 0xFF
_REQUEST: Final = struct.Struct(">HHHBBHH")
_RESPONSE_HEADER: Final = struct.Struct(">HHHB")
_WRITE_ECHO: Final = struct.Struct(">HH")
_CLOSED_BY_PEER: Final = "Connection closed by the controller."

type _Streams = tuple[asyncio.StreamReader, asyncio.StreamWriter]


@runtime_checkable
class ModbusTransport(Protocol):
    """What CTS700 needs from a Modbus link.

    The method signatures match ``modbus_connection.ModbusUnit``.
    """

    @property
    def connected(self) -> bool:
        """True while a usable link exists.

        CTS700 uses it to tell a rejected read from a lost link.
        """

    async def read_holding_registers(self, address: int, count: int) -> list[int]:
        """Read holding registers with function code 3.

        Return exactly `count` unsigned 16-bit values. Raise ModbusExceptionResponse
        or NilanConnectionError (including NilanTimeoutError and NilanProtocolError).
        """

    async def write_register(self, address: int, value: int) -> None:
        """Write one holding register with function code 6.

        `value` is 0..65535. Return only after the echo was verified. Raise
        NilanWriteError, ModbusExceptionResponse or NilanConnectionError.
        """


class ModbusTcpClient:
    """Dependency-free Modbus TCP client: one socket, one request in flight.

    Implements ModbusTransport. Every exchange and every connect attempt runs under one
    internal asyncio.Lock, so concurrent callers are serialized in FIFO order and at
    most one socket exists. A timeout, socket error, EOF or malformed response drops
    the socket. Requests then fail fast until the reconnect delay has passed, and the
    first request after it connects again. No background task or timer is started.
    """

    def __init__(
        self,
        host: str,
        *,
        port: int = DEFAULT_PORT,
        unit_id: int = DEFAULT_UNIT_ID,
        timeout: float = DEFAULT_TIMEOUT,
        reconnect_delay: float = DEFAULT_RECONNECT_DELAY,
    ) -> None:
        """Store the settings; performs no I/O.

        Raise NilanValueError for a port outside 1..65535, a unit ID outside 0..255, a
        timeout that is not positive, or a negative reconnect delay.
        """
        if not 1 <= port <= _MAX_UINT16:
            raise NilanValueError("The port must be from 1 to 65535.")
        if not 0 <= unit_id <= 255:
            raise NilanValueError("The unit ID must be from 0 to 255.")
        if not timeout > 0:
            raise NilanValueError("The timeout must be positive.")
        if not reconnect_delay >= 0:
            raise NilanValueError("The reconnect delay must not be negative.")
        self._host = host
        self._port = port
        self._unit_id = unit_id
        self._timeout = timeout
        self._reconnect_delay = reconnect_delay
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._closed = False
        self._dropped_at: float | None = None
        self._tid = 0
        self._lock = asyncio.Lock()

    @property
    def host(self) -> str:
        """The controller's host name or IP address."""
        return self._host

    @property
    def port(self) -> int:
        """The TCP port."""
        return self._port

    @property
    def unit_id(self) -> int:
        """The Modbus unit identifier sent in every request."""
        return self._unit_id

    @property
    def connected(self) -> bool:
        """True while a socket is open and the client has not been closed.

        A request queued before close() fails with "Client is closed."; reporting
        the link as down then makes CTS700 re-raise that error for an optional
        register instead of treating it as a rejected read.
        """
        return self._writer is not None and not self._closed

    @property
    def closed(self) -> bool:
        """True after close(); a closed client never connects again."""
        return self._closed

    async def connect(self) -> None:
        """Connect now, ignoring the reconnect delay; a no-op when already connected.

        Raise NilanTimeoutError when no connection is made within the timeout, and
        NilanConnectionError when the connection is refused or unreachable or the
        client is closed.
        """
        async with self._lock:
            if self._closed:
                raise NilanConnectionError("Client is closed.")
            if self._writer is None:
                await self._open()

    async def disconnect(self) -> None:
        """Drop the socket and start the reconnect delay; never raises.

        The client stays usable: the first request after the delay connects again.
        A no-op when not connected.
        """
        async with self._lock:
            writer = self._drop("disconnect requested")
        if writer is not None:
            await self._wait_closed(writer)

    async def close(self) -> None:
        """Drop the socket permanently and wait for it to close; never raises.

        Idempotent. A request already in flight finishes first; queued requests fail
        with NilanConnectionError.
        """
        self._closed = True
        async with self._lock:
            writer = self._drop("client closed")
        if writer is not None:
            await self._wait_closed(writer)

    async def read_holding_registers(self, address: int, count: int) -> list[int]:
        """Read `count` holding registers starting at `address` (function code 3).

        `address` must be 0..65535 and `count` 1..125, else NilanValueError is raised
        before any I/O. See ModbusTransport for the other errors.
        """
        _check_argument("address", address, 0, _MAX_UINT16)
        _check_argument("count", count, 1, _MAX_READ_COUNT)
        pdu = await self._request(_READ_HOLDING_REGISTERS, address, count)
        return list(struct.unpack(f">{count}H", pdu[2:]))

    async def write_register(self, address: int, value: int) -> None:
        """Write `value` to the holding register at `address` (function code 6).

        `address` and `value` must be 0..65535, else NilanValueError is raised before
        any I/O. See ModbusTransport for the other errors.
        """
        _check_argument("address", address, 0, _MAX_UINT16)
        _check_argument("value", value, 0, _MAX_UINT16)
        await self._request(_WRITE_SINGLE_REGISTER, address, value)

    async def _request(self, function: int, address: int, value: int) -> bytes:
        """Run one exchange under the lock and return the PDU of a normal response.

        Timeouts, socket errors, EOF, malformed frames and cancellation drop the
        socket. A Modbus exception response and a mismatched write echo keep it.
        """
        async with self._lock:
            reader, writer = await self._ensure_connected()
            self._tid = (self._tid + 1) & _MAX_TRANSACTION_ID
            tid = self._tid
            request = _REQUEST.pack(tid, 0, 6, self._unit_id, function, address, value)
            try:
                async with asyncio.timeout(self._timeout):
                    writer.write(request)
                    await writer.drain()
                    pdu = await self._read_pdu(reader, tid)
                _check_response(pdu, function, address, value)
            except NilanProtocolError as err:
                self._drop(str(err))
                raise
            except TimeoutError as err:
                self._drop("timed out")
                raise NilanTimeoutError("Timed out.") from err
            except asyncio.IncompleteReadError as err:
                self._drop("connection closed by the controller")
                raise NilanConnectionError(_CLOSED_BY_PEER) from err
            except OSError as err:
                reason = _reason(err)
                self._drop(reason)
                raise NilanConnectionError(reason) from err
            except asyncio.CancelledError:
                self._drop("request cancelled")
                raise
            return pdu

    async def _ensure_connected(self) -> _Streams:
        """Return the open streams, connecting first when allowed; needs the lock."""
        if self._closed:
            raise NilanConnectionError("Client is closed.")
        if self._reader is not None and self._writer is not None:
            return self._reader, self._writer
        if (
            self._dropped_at is not None
            and self._now() - self._dropped_at < self._reconnect_delay
        ):
            raise NilanConnectionError("Disconnected.")
        return await self._open()

    async def _open(self) -> _Streams:
        """Open the socket, recording the failure time on error; needs the lock."""
        try:
            async with asyncio.timeout(self._timeout):
                reader, writer = await asyncio.open_connection(self._host, self._port)
        except TimeoutError as err:
            self._dropped_at = self._now()
            raise NilanTimeoutError("Timed out.") from err
        except (OSError, UnicodeError) as err:
            self._dropped_at = self._now()
            raise NilanConnectionError(_reason(err)) from err
        sock = writer.get_extra_info("socket")
        if sock is not None:
            with contextlib.suppress(OSError):
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self._reader = reader
        self._writer = writer
        _LOGGER.debug("Connected to %s:%s", self._host, self._port)
        return reader, writer

    async def _read_pdu(self, reader: asyncio.StreamReader, tid: int) -> bytes:
        """Read one response frame and return its PDU after checking the header."""
        header = await reader.readexactly(_RESPONSE_HEADER.size)
        response_tid, protocol, length, unit = _RESPONSE_HEADER.unpack(header)
        if protocol != 0:
            raise NilanProtocolError(f"Unexpected protocol identifier {protocol}.")
        if not 2 <= length <= 254:
            raise NilanProtocolError(f"Invalid frame length {length}.")
        if response_tid != tid:
            raise NilanProtocolError(
                f"Unexpected transaction identifier {response_tid} (expected {tid})."
            )
        if unit != self._unit_id:
            raise NilanProtocolError(f"Unexpected unit identifier {unit}.")
        return await reader.readexactly(length - 1)

    def _drop(self, reason: str) -> asyncio.StreamWriter | None:
        """Forget the socket without waiting and start the reconnect delay.

        Return the closed writer, or None when there was no socket.
        """
        writer = self._writer
        self._reader = None
        self._writer = None
        if writer is None:
            return None
        self._dropped_at = self._now()
        _LOGGER.debug(
            "Dropped the connection to %s:%s: %s", self._host, self._port, reason
        )
        writer.close()
        return writer

    async def _wait_closed(self, writer: asyncio.StreamWriter) -> None:
        """Wait until a dropped socket has closed, ignoring socket errors."""
        with contextlib.suppress(OSError):
            async with asyncio.timeout(self._timeout):
                await writer.wait_closed()

    @staticmethod
    def _now() -> float:
        """Return the event loop clock; tests patch this to control time."""
        return asyncio.get_running_loop().time()


def _check_argument(name: str, value: int, minimum: int, maximum: int) -> None:
    """Raise NilanValueError unless `value` is an int from `minimum` to `maximum`."""
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not minimum <= value <= maximum
    ):
        raise NilanValueError(
            f"The {name} must be an integer from {minimum} to {maximum}."
        )


def _check_response(pdu: bytes, function: int, address: int, value: int) -> None:
    """Validate a response PDU against its request.

    Raise ModbusExceptionResponse for an exception response, NilanWriteError for a
    write echo with a different value, and NilanProtocolError for anything else that
    does not match the request.
    """
    if len(pdu) == 2 and pdu[0] == function | _EXCEPTION_FLAG:
        raise ModbusExceptionResponse(function, pdu[1])
    if pdu[0] != function:
        raise NilanProtocolError(f"Unexpected function code {pdu[0]} in the response.")
    if function == _READ_HOLDING_REGISTERS:
        if len(pdu) != 2 + 2 * value or pdu[1] != 2 * value:
            raise NilanProtocolError("Unexpected byte count in the response.")
        return
    if len(pdu) != 1 + _WRITE_ECHO.size:
        raise NilanProtocolError("Unexpected length of the write response.")
    echoed_address, echoed_value = _WRITE_ECHO.unpack(pdu[1:])
    if echoed_address != address:
        raise NilanProtocolError(
            f"The write response echoed register {echoed_address}, not {address}."
        )
    if echoed_value != value:
        raise NilanWriteError(address, value, echoed_value)


def _reason(err: BaseException) -> str:
    """Return a short readable reason for a socket error."""
    return str(err) or type(err).__name__
