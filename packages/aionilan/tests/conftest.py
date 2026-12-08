"""Shared fakes and fixtures for the aionilan tests: no sockets and no hardware."""

import asyncio
import struct
from collections.abc import Awaitable, Callable, Iterable

import pytest

from aionilan import ModbusExceptionResponse, ModbusTcpClient, NilanConnectionError
from aionilan.cts700 import (
    OperationMode,
    PauseOption,
    Register,
    SystemWorkingMode,
    VentilationMode,
    WeekScheduleRecord,
)

type RegisterValue = int | list[int] | Exception
type Responder = Callable[[bytes], bytes | Exception | None]

HOST = "192.0.2.1"
# Second 30, minute 45, hour 14, day 16, week day 7, month 8, year 26 (test:163).
CURRENT_TIME = [0x1E2D, 0x0E10, 0x0708, 0x1A00]
_RECORD = struct.Struct(">bbbhhbh")


def healthy_registers() -> dict[int, RegisterValue]:
    """Return the readings and settings of the plugin tests (test:150-164, 297-305)."""
    return {
        Register.MASTER_SENSOR_TEMPERATURE: 215,
        Register.OUTDOOR_TEMPERATURE: 0xFFC9,
        Register.PANEL_TEMPERATURE: 203,
        Register.ACTUAL_HUMIDITY: 48,
        Register.INLET_FAN_CONTROL: 55,
        Register.INLET_FILTER_REPLACEMENT_INTERVAL: 90,
        Register.INLET_FILTER_ELAPSED_DAYS: 59,
        Register.OUTLET_FILTER_REPLACEMENT_INTERVAL: 90,
        Register.OUTLET_FILTER_ELAPSED_DAYS: 90,
        Register.DHW_TOP_TANK_TEMPERATURE: 521,
        Register.CURRENT_TIME: list(CURRENT_TIME),
        Register.SYSTEM_WORKING_MODE: SystemWorkingMode.MANUAL.value,
        Register.PAUSE: PauseOption.DHW.value,
        Register.FAN_SPEED: 60,
        Register.ROOM_TEMPERATURE_SETPOINT: 225,
        Register.DHW_TEMPERATURE_SETPOINT: 500,
        Register.VENTILATION_MODE: VentilationMode.HEATING.value,
        Register.OPERATION_MODE: OperationMode.HEATING.value,
    }


def week_block(records: Iterable[WeekScheduleRecord]) -> list[int]:
    """Encode records as one 70-register week-program block (port of scheduleResult).

    Like the plugin test, temperatures are multiplied by 10 and truncated, so use
    values in whole or half degrees.
    """
    data = bytearray(140)
    for index, record in enumerate(records):
        _RECORD.pack_into(
            data,
            index * _RECORD.size,
            record.week_day,
            record.hour,
            record.minute,
            int(record.temperature * 10),
            int(record.dhw_temperature * 10),
            record.flags,
            record.fan_speed,
        )
    return list(struct.unpack(">70H", data))


def frame(tid: int, pdu: bytes, *, unit: int = 1, protocol: int = 0) -> bytes:
    """Wrap a PDU in a Modbus TCP header."""
    return struct.pack(">HHHB", tid, protocol, len(pdu) + 1, unit) + pdu


class FakeTransport:
    """In-memory ModbusTransport that records every request.

    `registers` maps an address to a value, a list of values, or an exception to
    raise. A missing address raises ModbusExceptionResponse(3, 2), and a stored
    NilanConnectionError also marks the transport as disconnected, like a dropped
    link. Writes update `registers` unless `write_hook` or `write_error` is set.
    Every call yields to the event loop once, like real I/O.
    """

    def __init__(self, registers: dict[int, RegisterValue] | None = None) -> None:
        self.registers: dict[int, RegisterValue] = dict(registers or {})
        self.connected = True
        self.reads: list[tuple[int, int]] = []
        self.writes: list[tuple[int, int]] = []
        self.write_error: Exception | None = None
        self.write_hook: Callable[[int, int], Awaitable[None]] | None = None

    async def read_holding_registers(self, address: int, count: int) -> list[int]:
        self.reads.append((address, count))
        await asyncio.sleep(0)
        if address not in self.registers:
            raise ModbusExceptionResponse(3, 2)
        value = self.registers[address]
        if isinstance(value, Exception):
            if isinstance(value, NilanConnectionError):
                self.connected = False
            raise value
        return list(value) if isinstance(value, list) else [value]

    async def write_register(self, address: int, value: int) -> None:
        self.writes.append((address, value))
        await asyncio.sleep(0)
        if self.write_hook is not None:
            await self.write_hook(address, value)
            return
        if self.write_error is not None:
            raise self.write_error
        self.registers[address] = value


class FakeClock:
    """Replacement for ModbusTcpClient._now that moves only when told to."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeSocket:
    """Records the socket options that the client sets."""

    def __init__(self) -> None:
        self.options: list[tuple[int, int, int]] = []

    def setsockopt(self, level: int, option: int, value: int) -> None:
        self.options.append((level, option, value))


class FakeWriter:
    """Stand-in for asyncio.StreamWriter that hands every request to a callback."""

    def __init__(self, on_write: Callable[[bytes], None]) -> None:
        self._on_write = on_write
        self.socket = FakeSocket()
        self.closed = False
        self.wait_closed_calls = 0

    def write(self, data: bytes) -> None:
        self._on_write(data)

    async def drain(self) -> None:
        await asyncio.sleep(0)

    def close(self) -> None:
        self.closed = True

    def is_closing(self) -> bool:
        return self.closed

    async def wait_closed(self) -> None:
        self.wait_closed_calls += 1
        await asyncio.sleep(0)

    def get_extra_info(self, name: str, default: object = None) -> object:
        return self.socket if name == "socket" else default


class FakeConnection:
    """Stand-in for asyncio.open_connection that scripts a Modbus TCP peer.

    Every request goes to `respond`, which returns the response bytes, an exception
    for the reader to raise, or None for no answer at all. `refuse` makes connecting
    fail, `hang_on_connect` makes it never finish, `hold` queues requests until
    release(), and `eof_after` closes each connection after that many requests.
    """

    def __init__(self, respond: Responder) -> None:
        self.respond = respond
        self.refuse: Exception | None = None
        self.hang_on_connect = False
        self.hold = False
        self.eof_after: int | None = None
        self.connects: list[tuple[str, int]] = []
        self.requests: list[bytes] = []
        self.writers: list[FakeWriter] = []
        self._held: list[tuple[bytes, asyncio.StreamReader]] = []

    async def open_connection(
        self,
        host: str,
        port: int,
    ) -> tuple[asyncio.StreamReader, FakeWriter]:
        self.connects.append((host, port))
        if self.hang_on_connect:
            await asyncio.Event().wait()
        if self.refuse is not None:
            raise self.refuse
        reader = asyncio.StreamReader()
        served = 0

        def on_write(request: bytes) -> None:
            nonlocal served
            served += 1
            self.requests.append(request)
            if self.eof_after is not None and served > self.eof_after:
                reader.feed_eof()
            elif self.hold:
                self._held.append((request, reader))
            else:
                self._answer(request, reader)

        writer = FakeWriter(on_write)
        self.writers.append(writer)
        return reader, writer

    def release(self) -> None:
        """Answer every held request."""
        held, self._held = self._held, []
        for request, reader in held:
            self._answer(request, reader)

    def _answer(self, request: bytes, reader: asyncio.StreamReader) -> None:
        response = self.respond(request)
        if isinstance(response, Exception):
            reader.set_exception(response)
        elif response is not None:
            reader.feed_data(response)


class FakeModbusServer:
    """Register-backed responder for FakeConnection that answers like a CTS 700."""

    def __init__(self) -> None:
        self.registers: dict[int, int] = {}
        self.exception_codes: dict[int, int] = {}
        self.echo_value: int | None = None

    def respond(self, request: bytes) -> bytes:
        tid, _, _, unit, function, address, value = struct.unpack(">HHHBBHH", request)
        if address in self.exception_codes:
            pdu = bytes([function | 0x80, self.exception_codes[address]])
        elif function == 3:
            values = [self.registers.get(address + i, 0) for i in range(value)]
            pdu = struct.pack(f">BB{value}H", function, 2 * value, *values)
        else:
            self.registers[address] = value
            echoed = value if self.echo_value is None else self.echo_value
            pdu = struct.pack(">BHH", function, address, echoed)
        return frame(tid, pdu, unit=unit)


class TcpHarness:
    """The fake connection, server and clock behind one ModbusTcpClient test."""

    def __init__(
        self,
        monkeypatch: pytest.MonkeyPatch,
        connection: FakeConnection,
        server: FakeModbusServer,
        clock: FakeClock,
    ) -> None:
        self._monkeypatch = monkeypatch
        self.connection = connection
        self.server = server
        self.clock = clock

    def new_client(self, *, timeout: float = 1.0, unit_id: int = 1) -> ModbusTcpClient:
        """Return a client for HOST that reads the fake clock."""
        client = ModbusTcpClient(HOST, unit_id=unit_id, timeout=timeout)
        self._monkeypatch.setattr(client, "_now", self.clock)
        return client


@pytest.fixture
def transport() -> FakeTransport:
    """Return an empty fake transport."""
    return FakeTransport()


@pytest.fixture
def tcp(monkeypatch: pytest.MonkeyPatch) -> TcpHarness:
    """Patch asyncio.open_connection in aionilan.modbus with a scripted peer."""
    server = FakeModbusServer()
    connection = FakeConnection(server.respond)
    monkeypatch.setattr(
        "aionilan.modbus.asyncio.open_connection",
        connection.open_connection,
    )
    return TcpHarness(monkeypatch, connection, server, FakeClock())
