"""Week-program block parsing and active-record selection."""

from __future__ import annotations

import struct
from typing import TYPE_CHECKING, Final

from ..exceptions import InvalidRegisterValueError
from .codec import registers_to_bytes
from .const import WEEK_PROGRAM_RECORDS_PER_BLOCK, Register
from .models import ControllerDateTime, WeekScheduleRecord

if TYPE_CHECKING:
    from collections.abc import Sequence

# Week day, hour, minute (int8), temperature, hot-water temperature (int16, tenths),
# flags (int8) and fan speed (int16), big-endian: 10 bytes per record.
_RECORD: Final = struct.Struct(">bbbhhbh")
_BLOCK_REGISTERS: Final = WEEK_PROGRAM_RECORDS_PER_BLOCK * _RECORD.size // 2
_MINUTES_PER_DAY: Final = 24 * 60


def parse_week_program_block(
    registers: Sequence[int],
) -> tuple[WeekScheduleRecord, ...]:
    """Decode one 70-register block into 0..14 records.

    Decoding stops at the first record whose week-day byte is 0. Raise
    InvalidRegisterValueError unless exactly 70 registers are given; the error names
    the first block (573) because the address of the block is not known here.
    """
    if len(registers) != _BLOCK_REGISTERS:
        raise InvalidRegisterValueError(
            Register.FIRST_WEEK_PROGRAM, None, "Invalid result returned."
        )
    data = registers_to_bytes(registers)
    records: list[WeekScheduleRecord] = []
    for weekday, hour, minute, room, dhw, flags, fan in _RECORD.iter_unpack(data):
        if weekday == 0:
            break
        records.append(
            WeekScheduleRecord(
                week_day=weekday,
                hour=hour,
                minute=minute,
                temperature=room / 10,
                dhw_temperature=dhw / 10,
                flags=flags,
                fan_speed=fan,
            )
        )
    return tuple(records)


def find_active_week_record(
    records: Sequence[WeekScheduleRecord], now: ControllerDateTime
) -> WeekScheduleRecord | None:
    """Return the record that is active at `now` (Modbus:479-497).

    No records gives None, and a single record is always active. Otherwise the latest
    record at or before `now` in the week wins, wrapping around to the last record of
    the week before the first record of the week has started. Seconds are ignored, and
    of two records at the same minute the later one in controller order wins.
    """
    if not records:
        return None
    if len(records) == 1:
        return records[0]
    current = _minute_of_week(now)
    ordered = sorted(records, key=_minute_of_week)
    for record in reversed(ordered):
        if _minute_of_week(record) <= current:
            return record
    return ordered[-1]


def _minute_of_week(value: ControllerDateTime | WeekScheduleRecord) -> int:
    """Return the minute of the week, counting from 00:00 on week day 1."""
    return (value.week_day - 1) * _MINUTES_PER_DAY + value.hour * 60 + value.minute
