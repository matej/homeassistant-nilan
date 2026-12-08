"""Tests for CTS700 writes, including the shared pause register."""

import asyncio
import math
from collections.abc import Awaitable, Callable
from typing import cast

import pytest

from aionilan import (
    InvalidRegisterValueError,
    ModbusExceptionResponse,
    NilanValueError,
    NilanWriteError,
)
from aionilan.cts700 import CTS700, PauseOption, Register, VentilationMode
from conftest import FakeTransport


async def test_setters_encode_values(transport: FakeTransport) -> None:
    device = CTS700(transport)

    fan_speed = await device.set_fan_speed(55.9)
    room = await device.set_room_temperature_setpoint(21.5)
    dhw = await device.set_dhw_temperature_setpoint(52)
    await device.reset_inlet_filter()
    await device.reset_outlet_filter()
    mode = await device.set_ventilation_mode(VentilationMode.COOLING)

    assert (fan_speed, room, dhw) == (55, 21.5, 52.0)
    assert mode is VentilationMode.COOLING
    assert transport.writes == [
        (Register.FAN_SPEED, 55),
        (Register.ROOM_TEMPERATURE_SETPOINT, 215),
        (Register.DHW_TEMPERATURE_SETPOINT, 520),
        (Register.INLET_FILTER_RESET, 1),
        (Register.OUTLET_FILTER_RESET, 1),
        (Register.VENTILATION_MODE, 1),
    ]
    assert transport.reads == []


@pytest.mark.parametrize(
    ("celsius", "raw", "written"),
    [
        (21.25, 213, 21.3),
        (22.54, 225, 22.5),
        (22.56, 226, 22.6),
        (5, 50, 5.0),
        (50, 500, 50.0),
    ],
)
async def test_room_setpoint_is_rounded_like_javascript(
    transport: FakeTransport,
    celsius: float,
    raw: int,
    written: float,
) -> None:
    result = await CTS700(transport).set_room_temperature_setpoint(celsius)

    assert result == written
    assert transport.writes == [(Register.ROOM_TEMPERATURE_SETPOINT, raw)]


@pytest.mark.parametrize(
    ("celsius", "raw"),
    [(10, 100), (64.95, 650), (65, 650)],
)
async def test_dhw_setpoint_bounds(
    transport: FakeTransport,
    celsius: float,
    raw: int,
) -> None:
    await CTS700(transport).set_dhw_temperature_setpoint(celsius)

    assert transport.writes == [(Register.DHW_TEMPERATURE_SETPOINT, raw)]


@pytest.mark.parametrize(
    ("percent", "raw"),
    [(20, 20), (20.9, 20), (99.99, 99), (100, 100)],
)
async def test_fan_speed_is_rounded_down(
    transport: FakeTransport,
    percent: float,
    raw: int,
) -> None:
    written = await CTS700(transport).set_fan_speed(percent)

    assert written == raw
    assert transport.writes == [(Register.FAN_SPEED, raw)]


async def test_ventilation_mode_accepts_its_int_value(
    transport: FakeTransport,
) -> None:
    mode = await CTS700(transport).set_ventilation_mode(cast("VentilationMode", 2))

    assert mode is VentilationMode.HEATING
    assert transport.writes == [(Register.VENTILATION_MODE, 2)]


@pytest.mark.parametrize(
    "call",
    [
        lambda device: device.set_fan_speed(19),
        lambda device: device.set_fan_speed(101),
        lambda device: device.set_room_temperature_setpoint(4.5),
        lambda device: device.set_dhw_temperature_setpoint(9.5),
        lambda device: device.set_dhw_temperature_setpoint(66),
        lambda device: device.set_ventilation_mode(99),
        lambda device: device.set_fan_speed(math.nan),
        lambda device: device.set_fan_speed(True),
        lambda device: device.set_fan_speed(math.inf),
        lambda device: device.set_fan_speed("50"),
        lambda device: device.set_room_temperature_setpoint(math.nan),
        lambda device: device.set_dhw_temperature_setpoint(-math.inf),
        lambda device: device.set_ventilation_mode(True),
        lambda device: device.set_ventilation_mode(1.0),
        lambda device: device.set_ventilation_mode("1"),
    ],
    ids=[
        "fan-19",
        "fan-101",
        "room-4.5",
        "dhw-9.5",
        "dhw-66",
        "mode-99",
        "fan-nan",
        "fan-bool",
        "fan-infinity",
        "fan-string",
        "room-nan",
        "dhw-infinity",
        "mode-bool",
        "mode-float",
        "mode-string",
    ],
)
async def test_setters_reject_out_of_range(
    transport: FakeTransport,
    call: Callable[[CTS700], Awaitable[object]],
) -> None:
    with pytest.raises(NilanValueError):
        await call(CTS700(transport))

    assert transport.reads == []
    assert transport.writes == []


async def test_pause_rmw_rejects_invalid_current_value(
    transport: FakeTransport,
) -> None:
    transport.registers[Register.PAUSE] = 99
    device = CTS700(transport)

    with pytest.raises(InvalidRegisterValueError) as exc_info:
        await device.set_ventilation_paused(True)
    writes_after_failure = list(transport.writes)
    transport.registers[Register.PAUSE] = PauseOption.DISABLED.value
    result = await device.set_dhw_paused(True)

    assert str(exc_info.value) == "Invalid pause option value."
    assert writes_after_failure == []
    assert result is PauseOption.DHW


async def test_setter_propagates_write_error(transport: FakeTransport) -> None:
    transport.write_error = NilanWriteError(Register.FAN_SPEED, 50, 20)

    with pytest.raises(NilanWriteError) as exc_info:
        await CTS700(transport).set_fan_speed(50)

    assert str(exc_info.value) == "Setting value failed."
    assert transport.writes == [(Register.FAN_SPEED, 50)]


async def test_ventilation_pause_preserves_dhw_bit(transport: FakeTransport) -> None:
    transport.registers[Register.PAUSE] = PauseOption.DHW.value
    device = CTS700(transport)

    paused = await device.set_ventilation_paused(True)
    resumed = await device.set_ventilation_paused(False)

    assert paused is PauseOption.ALL
    assert resumed is PauseOption.DHW
    assert transport.writes == [
        (Register.PAUSE, PauseOption.ALL),
        (Register.PAUSE, PauseOption.DHW),
    ]


async def test_dhw_pause_preserves_ventilation_bit(transport: FakeTransport) -> None:
    transport.registers[Register.PAUSE] = PauseOption.VENTILATION.value
    device = CTS700(transport)

    paused = await device.set_dhw_paused(True)
    resumed = await device.set_dhw_paused(False)

    assert paused is PauseOption.ALL
    assert resumed is PauseOption.VENTILATION
    assert transport.writes == [
        (Register.PAUSE, PauseOption.ALL),
        (Register.PAUSE, PauseOption.VENTILATION),
    ]


async def test_pause_write_is_issued_even_when_unchanged(
    transport: FakeTransport,
) -> None:
    transport.registers[Register.PAUSE] = PauseOption.VENTILATION.value

    result = await CTS700(transport).set_ventilation_paused(True)

    assert result is PauseOption.VENTILATION
    assert transport.reads == [(Register.PAUSE, 1)]
    assert transport.writes == [(Register.PAUSE, PauseOption.VENTILATION)]


async def test_concurrent_pause_changes_are_serialized(
    transport: FakeTransport,
) -> None:
    transport.registers[Register.PAUSE] = PauseOption.DISABLED.value
    device = CTS700(transport)

    ventilation, dhw = await asyncio.gather(
        device.set_ventilation_paused(True),
        device.set_dhw_paused(True),
    )

    assert ventilation is PauseOption.VENTILATION
    assert dhw is PauseOption.ALL
    assert transport.registers[Register.PAUSE] == PauseOption.ALL
    assert transport.writes == [
        (Register.PAUSE, PauseOption.VENTILATION),
        (Register.PAUSE, PauseOption.ALL),
    ]


async def test_pause_queue_continues_after_failure(transport: FakeTransport) -> None:
    transport.registers[Register.PAUSE] = PauseOption.DISABLED.value
    attempts = 0

    async def fail_first_write(address: int, value: int) -> None:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise ModbusExceptionResponse(6, 4)
        transport.registers[address] = value

    transport.write_hook = fail_first_write
    device = CTS700(transport)

    first = asyncio.create_task(device.set_ventilation_paused(True))
    second = asyncio.create_task(device.set_dhw_paused(True))
    with pytest.raises(ModbusExceptionResponse):
        await first
    result = await second

    assert result is PauseOption.DHW
    assert transport.writes == [
        (Register.PAUSE, PauseOption.VENTILATION),
        (Register.PAUSE, PauseOption.DHW),
    ]
