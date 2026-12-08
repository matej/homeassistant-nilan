"""Tests for the pure codec helpers."""

import math
from collections.abc import Callable
from enum import IntEnum

import pytest

from aionilan import InvalidRegisterValueError
from aionilan.cts700 import (
    OperationMode,
    PauseOption,
    Register,
    SystemWorkingMode,
    VentilationMode,
    js_round,
)
from aionilan.cts700.codec import (
    decode_datetime,
    decode_enum,
    decode_filter_elapsed,
    decode_filter_interval,
    decode_mac,
    decode_percentage,
    decode_software_version,
    decode_temperature,
    encode_percentage,
    encode_temperature,
    registers_to_bytes,
    to_int16,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (2.5, 3),
        (3.5, 4),
        (0.5, 1),
        (-0.5, 0),
        (-2.5, -2),
        (0.49999999999999994, 0),
        (1.4, 1),
        (-1.6, -2),
        (212.5, 213),
        (225.49999999999997, 225),
    ],
)
def test_js_round(value: float, expected: int) -> None:
    assert js_round(value) == expected


def test_js_round_matches_floor_of_value_plus_half_on_tenths() -> None:
    for tenths in range(50, 651):
        value = tenths / 10
        assert js_round(value) == math.floor(value + 0.5), value


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(0, 0), (0x7FFF, 32767), (0x8000, -32768), (0xFFFF, -1)],
)
def test_to_int16(raw: int, expected: int) -> None:
    assert to_int16(raw) == expected


def test_temperature_encoding() -> None:
    assert encode_temperature(-5.5) == 0xFFC9
    assert decode_temperature(0xFFC9) == -5.5
    assert encode_temperature(21.5) == 215
    assert decode_temperature(215) == 21.5
    assert encode_temperature(21.25) == 213
    assert encode_temperature(0.0) == 0


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(29, None), (30, 30), (360, 360), (361, None)],
)
def test_decode_filter_interval(raw: int, expected: int | None) -> None:
    assert decode_filter_interval(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(0, 0), (29, 29), (360, 360), (361, None)],
)
def test_decode_filter_elapsed(raw: int, expected: int | None) -> None:
    assert decode_filter_elapsed(raw) == expected


def test_percentages() -> None:
    assert decode_percentage(Register.FAN_SPEED, 0) == 0
    assert decode_percentage(Register.FAN_SPEED, 100) == 100
    assert encode_percentage(55.9) == 55
    assert encode_percentage(20) == 20


def test_decode_percentage_rejects_values_above_100() -> None:
    with pytest.raises(InvalidRegisterValueError) as exc_info:
        decode_percentage(Register.FAN_SPEED, 101)

    assert str(exc_info.value) == "Value outside of acceptable range."
    assert (exc_info.value.register, exc_info.value.value) == (4747, 101)


def test_decode_enum_returns_members() -> None:
    assert decode_enum(PauseOption, Register.PAUSE, 3) is PauseOption.ALL
    assert decode_enum(SystemWorkingMode, 1047, 1) is SystemWorkingMode.AUTO


@pytest.mark.parametrize(
    ("enum_cls", "raw", "message"),
    [
        (PauseOption, 4, "Invalid pause option value."),
        (VentilationMode, 3, "Invalid ventilation mode value."),
        (OperationMode, 5, "Invalid operation mode value."),
        (SystemWorkingMode, 6, "Invalid system working mode value."),
    ],
)
def test_decode_enum_rejects_unknown_values(
    enum_cls: type[IntEnum],
    raw: int,
    message: str,
) -> None:
    with pytest.raises(InvalidRegisterValueError) as exc_info:
        decode_enum(enum_cls, 1, raw)

    assert str(exc_info.value) == message
    assert (exc_info.value.register, exc_info.value.value) == (1, raw)


def test_multi_register_decoders() -> None:
    time_fields = decode_datetime([0x1E2D, 0x0E10, 0x0708, 0x1A00])
    signed_fields = decode_datetime([0xFF00, 0, 0, 0])

    assert registers_to_bytes([0x0102, 0x0304]) == b"\x01\x02\x03\x04"
    assert decode_mac([0x0011, 0x2233, 0x4455, 0, 0, 0, 0, 0]) == "00:11:22:33:44:55"
    assert decode_mac([0xABCD, 0xEF01, 0x0203, 0, 0, 0, 0, 0]) == "AB:CD:EF:01:02:03"
    assert decode_software_version([0x0102, 0x0304]) == "4.515.1"
    assert decode_software_version([0xFF02, 0x03FE]) == "-2.515.-1"
    assert time_fields == (30, 45, 14, 16, 7, 8, 26)
    assert signed_fields == (-1, 0, 0, 0, 0, 0, 0)


@pytest.mark.parametrize(
    ("decoder", "registers"),
    [
        (decode_mac, [0] * 7),
        (decode_software_version, [0]),
        (decode_datetime, [0] * 5),
    ],
    ids=["mac", "software-version", "datetime"],
)
def test_multi_register_decoders_require_the_exact_count(
    decoder: Callable[[list[int]], object],
    registers: list[int],
) -> None:
    with pytest.raises(InvalidRegisterValueError) as exc_info:
        decoder(registers)

    assert str(exc_info.value) == "Invalid result returned."
    assert exc_info.value.value is None
