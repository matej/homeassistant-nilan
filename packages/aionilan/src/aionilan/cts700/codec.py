"""Pure encode and decode helpers for CTS 700 register values (no I/O).

Registers arrive as unsigned 16-bit values. Temperatures are signed tenths of a degree
Celsius on the wire. Multi-register values are read as big-endian bytes, like the
plugin's ``result.buffer``.
"""

from __future__ import annotations

import math
import re
import struct
from typing import TYPE_CHECKING, Final

from ..exceptions import InvalidRegisterValueError
from .const import Register

if TYPE_CHECKING:
    from collections.abc import Sequence
    from enum import IntEnum

_OUT_OF_RANGE: Final = "Value outside of acceptable range."
_INVALID_RESULT: Final = "Invalid result returned."
_WORD_BOUNDARY: Final = re.compile(r"(?<!^)(?=[A-Z])")


def js_round(x: float) -> int:
    """Round like JavaScript ``Math.round``: ties go toward positive infinity.

    This is the only rounding helper for values the plugin rounded with
    ``Math.round``: 2.5 becomes 3, -0.5 becomes 0 and -2.5 becomes -2.
    """
    floored = math.floor(x)
    return floored + 1 if x - floored >= 0.5 else floored


def to_int16(raw: int) -> int:
    """Interpret an unsigned 16-bit register value as a signed 16-bit integer."""
    return raw - 0x10000 if raw >= 0x8000 else raw


def decode_temperature(raw: int) -> float:
    """Decode a signed register value in tenths to degrees Celsius."""
    return to_int16(raw) / 10


def encode_temperature(celsius: float) -> int:
    """Encode degrees Celsius as an unsigned register value in tenths."""
    value = js_round(celsius * 10)
    return value + 0x10000 if value < 0 else value


def decode_percentage(register: int, raw: int) -> int:
    """Return a percentage, or raise InvalidRegisterValueError outside 0..100."""
    if not 0 <= raw <= 100:
        raise InvalidRegisterValueError(register, raw, _OUT_OF_RANGE)
    return raw


def encode_percentage(value: float) -> int:
    """Encode a range-checked percentage by rounding it down."""
    return math.floor(value)


def decode_filter_interval(raw: int) -> int | None:
    """Return a filter replacement interval in days, or None outside 30..360."""
    return raw if 30 <= raw <= 360 else None


def decode_filter_elapsed(raw: int) -> int | None:
    """Return the elapsed filter days, or None above 360."""
    return raw if raw <= 360 else None


def decode_enum[E: IntEnum](enum_cls: type[E], register: int, raw: int) -> E:
    """Return the member of `enum_cls` for `raw`.

    Raise InvalidRegisterValueError with the plugin's message, for example "Invalid
    pause option value.", when `raw` is not a member.
    """
    try:
        return enum_cls(raw)
    except ValueError as err:
        label = _WORD_BOUNDARY.sub(" ", enum_cls.__name__).lower()
        message = f"Invalid {label} value."
        raise InvalidRegisterValueError(register, raw, message) from err


def registers_to_bytes(registers: Sequence[int]) -> bytes:
    """Pack register values big-endian, two bytes each."""
    return struct.pack(f">{len(registers)}H", *registers)


def decode_datetime(
    registers: Sequence[int],
) -> tuple[int, int, int, int, int, int, int]:
    """Decode the controller clock (4 registers) into its seven signed byte fields.

    The fields are second, minute, hour, day, week day, month and two-digit year, in
    that order; the eighth byte is ignored. CTS700 builds a ControllerDateTime from
    them.
    """
    _require_count(registers, 4, Register.CURRENT_TIME)
    data = registers_to_bytes(registers)
    second, minute, hour, day, week_day, month, year = struct.unpack(">7b", data[:7])
    return second, minute, hour, day, week_day, month, year


def decode_mac(registers: Sequence[int]) -> str:
    """Return the MAC address (8 registers) as upper-case hex pairs joined by colons.

    Only the first six bytes are used, for example "00:11:22:33:44:55".
    """
    _require_count(registers, 8, Register.MAC_ADDRESS)
    return ":".join(f"{byte:02X}" for byte in registers_to_bytes(registers)[:6])


def decode_software_version(registers: Sequence[int]) -> str:
    """Decode the software version (2 registers) as minor.middle.major.

    The byte layout is major (int8), middle (int16) and minor (int8); the reversed
    order matches the panel display.
    """
    _require_count(registers, 2, Register.SOFTWARE_VERSION)
    major, middle, minor = struct.unpack(">bhb", registers_to_bytes(registers))
    return f"{minor}.{middle}.{major}"


def _require_count(registers: Sequence[int], count: int, register: int) -> None:
    """Raise InvalidRegisterValueError unless exactly `count` registers were read."""
    if len(registers) != count:
        raise InvalidRegisterValueError(register, None, _INVALID_RESULT)
