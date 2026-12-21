"""Tests for the dependency-free Modbus TCP client; no sockets are opened."""

import asyncio
import math
import socket
from collections.abc import Callable
from typing import Any

import pytest

from aionilan import (
    DEFAULT_PORT,
    DEFAULT_RECONNECT_DELAY,
    DEFAULT_TIMEOUT,
    DEFAULT_UNIT_ID,
    InvalidRegisterValueError,
    ModbusExceptionResponse,
    ModbusTcpClient,
    ModbusTransport,
    NilanConnectionError,
    NilanError,
    NilanProtocolError,
    NilanTimeoutError,
    NilanValueError,
    NilanWriteError,
)
from conftest import HOST, TcpHarness, frame

# One holding register with the value 55.
READ_PDU = bytes.fromhex("03 02 0037")


async def settle() -> None:
    """Let the other tasks run until they wait for I/O."""
    for _ in range(20):
        await asyncio.sleep(0)


def connection_reset(request: bytes) -> Exception:
    """Answer a request by resetting the connection."""
    return ConnectionResetError(54, "Connection reset by peer")


def tid_of(request: bytes) -> int:
    """Return the transaction identifier of a request frame."""
    return int.from_bytes(request[:2])


async def test_connect_uses_defaults(
    monkeypatch: pytest.MonkeyPatch,
    tcp: TcpHarness,
) -> None:
    delays: list[float | None] = []
    real_timeout = asyncio.timeout

    def recording_timeout(delay: float | None) -> asyncio.Timeout:
        delays.append(delay)
        return real_timeout(delay)

    monkeypatch.setattr("aionilan.modbus.asyncio.timeout", recording_timeout)
    tcp.server.registers[4747] = 60
    client = ModbusTcpClient(HOST)

    await client.connect()
    values = await client.read_holding_registers(4747, 1)

    assert (DEFAULT_PORT, DEFAULT_UNIT_ID, DEFAULT_TIMEOUT) == (502, 1, 5.0)
    assert DEFAULT_RECONNECT_DELAY == 10.0
    assert (client.host, client.port, client.unit_id) == (HOST, 502, 1)
    assert values == [60]
    assert tcp.connection.connects == [(HOST, 502)]
    assert tcp.connection.requests[0][6] == 1
    assert delays == [5.0, 5.0]
    options = tcp.connection.writers[0].socket.options
    assert options == [(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)]


def test_client_implements_transport_protocol() -> None:
    assert isinstance(ModbusTcpClient(HOST), ModbusTransport)


async def test_first_request_connects_lazily(tcp: TcpHarness) -> None:
    tcp.server.registers.update({4746: 225, 4747: 60})
    client = tcp.new_client()
    connected_before = client.connected

    values = await client.read_holding_registers(4746, 2)
    await client.connect()

    assert not connected_before
    assert values == [225, 60]
    assert len(tcp.connection.connects) == 1


@pytest.mark.parametrize(
    ("failure", "error", "message"),
    [
        ("reset", NilanConnectionError, "[Errno 54] Connection reset by peer"),
        ("eof", NilanConnectionError, "Connection closed by the controller."),
        ("timeout", NilanTimeoutError, "Timed out."),
    ],
)
async def test_socket_error_drops_and_reconnects_after_delay(
    tcp: TcpHarness,
    failure: str,
    error: type[NilanConnectionError],
    message: str,
) -> None:
    tcp.server.registers[4747] = 60
    client = tcp.new_client(timeout=0.05)
    assert await client.read_holding_registers(4747, 1) == [60]
    if failure == "reset":
        tcp.connection.respond = connection_reset
    elif failure == "eof":
        tcp.connection.eof_after = 1
    else:
        tcp.connection.respond = lambda _: None

    with pytest.raises(error) as failed:
        await client.read_holding_registers(4747, 1)
    tcp.connection.respond = tcp.server.respond
    tcp.connection.eof_after = None
    tcp.clock.advance(DEFAULT_RECONNECT_DELAY - 0.5)
    with pytest.raises(NilanConnectionError) as throttled:
        await client.read_holding_registers(4747, 1)
    connects_inside_delay = len(tcp.connection.connects)
    tcp.clock.advance(0.5)
    values = await client.read_holding_registers(4747, 1)

    assert type(failed.value) is error
    assert str(failed.value) == message
    assert tcp.connection.writers[0].closed
    assert str(throttled.value) == "Disconnected."
    assert connects_inside_delay == 1
    assert values == [60]
    assert len(tcp.connection.connects) == 2
    assert client.connected


async def test_close_prevents_reconnect(tcp: TcpHarness) -> None:
    client = tcp.new_client(timeout=0.05)
    await client.connect()
    tcp.connection.respond = lambda _: None
    with pytest.raises(NilanTimeoutError):
        await client.read_holding_registers(4747, 1)

    await client.close()
    tcp.clock.advance(60)
    with pytest.raises(NilanConnectionError) as request_error:
        await client.read_holding_registers(4747, 1)
    with pytest.raises(NilanConnectionError) as connect_error:
        await client.connect()

    assert client.closed
    assert str(request_error.value) == "Client is closed."
    assert str(connect_error.value) == "Client is closed."
    assert len(tcp.connection.connects) == 1


async def test_connect_failure_raises_and_starts_delay(tcp: TcpHarness) -> None:
    tcp.connection.refuse = ConnectionRefusedError(61, "Connection refused")
    client = tcp.new_client()

    with pytest.raises(NilanConnectionError) as refused:
        await client.connect()
    tcp.connection.refuse = None
    with pytest.raises(NilanConnectionError) as throttled:
        await client.read_holding_registers(4747, 1)
    connects_inside_delay = len(tcp.connection.connects)
    await client.connect()

    assert str(refused.value) == "[Errno 61] Connection refused"
    assert not isinstance(refused.value, NilanTimeoutError)
    assert str(throttled.value) == "Disconnected."
    assert connects_inside_delay == 1
    assert len(tcp.connection.connects) == 2
    assert client.connected


async def test_connect_timeout_raises_timeout_error(tcp: TcpHarness) -> None:
    tcp.connection.hang_on_connect = True
    client = tcp.new_client(timeout=0.01)

    with pytest.raises(NilanTimeoutError) as exc_info:
        await client.connect()

    assert str(exc_info.value) == "Timed out."
    assert isinstance(exc_info.value, TimeoutError)
    assert not client.connected


async def test_invalid_host_name_raises_connection_error(tcp: TcpHarness) -> None:
    tcp.connection.refuse = UnicodeError("label empty or too long")
    client = tcp.new_client()

    with pytest.raises(NilanConnectionError) as exc_info:
        await client.connect()

    assert str(exc_info.value) == "label empty or too long"


async def test_requests_fail_fast_inside_reconnect_delay(tcp: TcpHarness) -> None:
    client = tcp.new_client()
    await client.connect()
    await client.disconnect()

    with pytest.raises(NilanConnectionError) as exc_info:
        await client.write_register(4747, 60)
    requests_inside_delay = len(tcp.connection.requests)
    tcp.clock.advance(DEFAULT_RECONNECT_DELAY)
    await client.write_register(4747, 60)

    assert str(exc_info.value) == "Disconnected."
    assert requests_inside_delay == 0
    assert tcp.connection.writers[0].closed
    assert tcp.connection.writers[0].wait_closed_calls == 1
    assert len(tcp.connection.connects) == 2
    assert tcp.server.registers[4747] == 60


async def test_disconnect_when_not_connected_is_a_noop(tcp: TcpHarness) -> None:
    tcp.server.registers[4747] = 60
    client = tcp.new_client()

    await client.disconnect()
    values = await client.read_holding_registers(4747, 1)

    assert values == [60]
    assert len(tcp.connection.connects) == 1


async def test_request_frames_are_exact(tcp: TcpHarness) -> None:
    tcp.server.registers[4747] = 55
    client = tcp.new_client()

    values = await client.read_holding_registers(4747, 1)
    await client.write_register(4747, 60)

    assert values == [55]
    assert tcp.connection.requests == [
        bytes.fromhex("0001 0000 0006 01 03 128B 0001"),
        bytes.fromhex("0002 0000 0006 01 06 128B 003C"),
    ]


async def test_transaction_id_wraps_and_unit_id_is_sent(tcp: TcpHarness) -> None:
    client = tcp.new_client(unit_id=7)
    client._tid = 0xFE

    await client.write_register(1, 2)
    await client.write_register(1, 2)

    assert tcp.connection.requests == [
        bytes.fromhex("00FF 0000 0006 07 06 0001 0002"),
        bytes.fromhex("0000 0000 0006 07 06 0001 0002"),
    ]


async def test_exception_response_keeps_connection(tcp: TcpHarness) -> None:
    tcp.server.exception_codes[4699] = 2
    tcp.server.registers[4747] = 60
    client = tcp.new_client()

    with pytest.raises(ModbusExceptionResponse) as exc_info:
        await client.read_holding_registers(4699, 1)
    still_connected = client.connected
    values = await client.read_holding_registers(4747, 1)

    error = exc_info.value
    assert (error.function_code, error.exception_code) == (3, 2)
    assert str(error) == "Modbus exception 2: Illegal data address."
    assert still_connected
    assert values == [60]
    assert len(tcp.connection.connects) == 1


async def test_write_exception_response_keeps_connection(tcp: TcpHarness) -> None:
    tcp.server.exception_codes[4747] = 3
    client = tcp.new_client()

    with pytest.raises(ModbusExceptionResponse) as exc_info:
        await client.write_register(4747, 500)

    assert (exc_info.value.function_code, exc_info.value.exception_code) == (6, 3)
    assert client.connected


@pytest.mark.parametrize(
    "build",
    [
        lambda tid: frame(tid + 1, READ_PDU),
        lambda tid: frame(tid, READ_PDU, unit=2),
        lambda tid: frame(tid, READ_PDU, protocol=1),
        lambda tid: frame(tid, bytes.fromhex("04 02 0037")),
        lambda tid: frame(tid, bytes.fromhex("03 04 0037 0000")),
        lambda tid: frame(tid, bytes.fromhex("03 04 0037")),
        lambda tid: frame(tid, bytes.fromhex("83 02 00")),
        lambda tid: frame(tid, b""),
        lambda tid: frame(tid, bytes(254)),
    ],
    ids=[
        "transaction-id",
        "unit-id",
        "protocol-id",
        "function-code",
        "pdu-length",
        "byte-count",
        "exception-length",
        "frame-too-short",
        "frame-too-long",
    ],
)
async def test_malformed_read_response_raises_protocol_error_and_drops(
    tcp: TcpHarness,
    build: Callable[[int], bytes],
) -> None:
    tcp.connection.respond = lambda request: build(tid_of(request))
    client = tcp.new_client()

    with pytest.raises(NilanProtocolError) as exc_info:
        await client.read_holding_registers(4747, 1)

    assert str(exc_info.value)
    assert not client.connected
    assert tcp.connection.writers[0].closed


@pytest.mark.parametrize(
    "build",
    [
        lambda tid: frame(tid, bytes.fromhex("06 128C 003C")),
        lambda tid: frame(tid, bytes.fromhex("06 128B")),
    ],
    ids=["echoed-address", "pdu-length"],
)
async def test_malformed_write_response_raises_protocol_error_and_drops(
    tcp: TcpHarness,
    build: Callable[[int], bytes],
) -> None:
    tcp.connection.respond = lambda request: build(tid_of(request))
    client = tcp.new_client()

    with pytest.raises(NilanProtocolError):
        await client.write_register(4747, 60)

    assert not client.connected
    assert tcp.connection.writers[0].closed


async def test_write_echo_mismatch_raises_write_error_and_keeps_connection(
    tcp: TcpHarness,
) -> None:
    tcp.server.echo_value = 20
    client = tcp.new_client()

    with pytest.raises(NilanWriteError) as exc_info:
        await client.write_register(4747, 50)
    still_connected = client.connected
    tcp.server.echo_value = None
    await client.write_register(4747, 50)

    error = exc_info.value
    assert (error.address, error.requested, error.echoed) == (4747, 50, 20)
    assert str(error) == "Setting value failed."
    assert still_connected
    assert len(tcp.connection.connects) == 1


async def test_socket_error_without_message_uses_type_name(tcp: TcpHarness) -> None:
    tcp.connection.respond = lambda _: ConnectionResetError()
    client = tcp.new_client()

    with pytest.raises(NilanConnectionError) as exc_info:
        await client.read_holding_registers(4747, 1)

    assert str(exc_info.value) == "ConnectionResetError"


async def test_concurrent_requests_never_interleave(tcp: TcpHarness) -> None:
    tcp.server.registers.update({4746: 225, 4747: 60})
    client = tcp.new_client()
    tcp.connection.hold = True

    first = asyncio.create_task(client.read_holding_registers(4747, 1))
    second = asyncio.create_task(client.read_holding_registers(4746, 1))
    await settle()
    sent_before_first_answer = len(tcp.connection.requests)
    tcp.connection.release()
    await settle()
    sent_after_first_answer = len(tcp.connection.requests)
    tcp.connection.release()

    assert await first == [60]
    assert await second == [225]
    assert (sent_before_first_answer, sent_after_first_answer) == (1, 2)
    addresses = [request[8:10] for request in tcp.connection.requests]
    assert addresses == [bytes.fromhex("128B"), bytes.fromhex("128A")]


async def test_cancellation_mid_request_drops_connection(tcp: TcpHarness) -> None:
    client = tcp.new_client()
    tcp.connection.hold = True
    task = asyncio.create_task(client.read_holding_registers(4747, 1))
    await settle()

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert not client.connected
    assert tcp.connection.writers[0].closed


async def test_close_is_idempotent(tcp: TcpHarness) -> None:
    client = tcp.new_client()
    await client.connect()

    await client.close()
    await client.close()

    assert client.closed
    assert not client.connected
    assert tcp.connection.writers[0].closed
    assert tcp.connection.writers[0].wait_closed_calls == 1


async def test_close_waits_for_request_in_flight(tcp: TcpHarness) -> None:
    tcp.server.registers[4747] = 60
    client = tcp.new_client()
    tcp.connection.hold = True
    in_flight = asyncio.create_task(client.read_holding_registers(4747, 1))
    await settle()
    queued = asyncio.create_task(client.read_holding_registers(4747, 1))
    closing = asyncio.create_task(client.close())
    await settle()
    closed_while_in_flight = closing.done()

    tcp.connection.release()
    values = await in_flight
    await closing
    with pytest.raises(NilanConnectionError) as exc_info:
        await queued

    assert not closed_while_in_flight
    assert values == [60]
    assert str(exc_info.value) == "Client is closed."
    assert len(tcp.connection.requests) == 1
    assert tcp.connection.writers[0].closed


@pytest.mark.parametrize(
    ("address", "count"),
    [(0, 0), (0, 126), (-1, 1), (0x10000, 1)],
)
async def test_read_arguments_are_validated(
    tcp: TcpHarness,
    address: int,
    count: int,
) -> None:
    client = tcp.new_client()

    with pytest.raises(NilanValueError):
        await client.read_holding_registers(address, count)

    assert tcp.connection.connects == []


@pytest.mark.parametrize(
    ("address", "value"),
    [(0, 0x10000), (0, -1), (0x10000, 0)],
)
async def test_write_arguments_are_validated(
    tcp: TcpHarness,
    address: int,
    value: int,
) -> None:
    client = tcp.new_client()

    with pytest.raises(NilanValueError):
        await client.write_register(address, value)

    assert tcp.connection.connects == []


@pytest.mark.parametrize(
    "settings",
    [
        {"port": 0},
        {"port": 65536},
        {"unit_id": -1},
        {"unit_id": 256},
        {"timeout": 0.0},
        {"timeout": math.nan},
        {"reconnect_delay": -1.0},
    ],
)
def test_constructor_rejects_invalid_settings(settings: dict[str, Any]) -> None:
    with pytest.raises(NilanValueError):
        ModbusTcpClient(HOST, **settings)


def test_exception_messages_are_readable() -> None:
    errors: list[NilanError] = [
        NilanError("Failure."),
        NilanConnectionError("Disconnected."),
        NilanTimeoutError("Timed out."),
        NilanProtocolError("Unexpected unit identifier 2."),
        ModbusExceptionResponse(3, 2),
        NilanWriteError(4747, 50, 20),
        InvalidRegisterValueError(4747, 101, "Value outside of acceptable range."),
        NilanValueError("Value outside of acceptable range."),
    ]
    unknown = ModbusExceptionResponse(6, 99)

    assert all(str(error) for error in errors)
    assert str(unknown) == "Modbus exception 99: Unknown exception code."
    assert isinstance(NilanTimeoutError("Timed out."), TimeoutError)
    assert isinstance(NilanValueError("Bad value."), ValueError)
