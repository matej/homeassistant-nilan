"""Tests for week-program parsing, reading and active-record selection."""

import pytest

from aionilan import InvalidRegisterValueError
from aionilan.cts700 import (
    CTS700,
    ControllerDateTime,
    Register,
    WeekScheduleRecord,
    find_active_week_record,
    parse_week_program_block,
)
from conftest import FakeTransport, week_block

FULL_BLOCK = [WeekScheduleRecord(1, hour, 0, 20.0, 48.0, 0, 40) for hour in range(14)]
LATE_SUNDAY = WeekScheduleRecord(7, 23, 0, 22.0, 52.0, 0, 70)


def at(week_day: int, hour: int, minute: int, second: int = 0) -> ControllerDateTime:
    """Return a controller time on the given week day."""
    return ControllerDateTime(second, minute, hour, 1, week_day, 1, 26)


async def test_selects_latest_active_record(transport: FakeTransport) -> None:
    records = [
        WeekScheduleRecord(1, 8, 0, 20.0, 48.0, 0, 40),
        WeekScheduleRecord(1, 18, 0, 22.0, 52.0, 0, 60),
        WeekScheduleRecord(5, 9, 30, 21.0, 50.0, 0, 50),
    ]
    transport.registers[Register.FIRST_WEEK_PROGRAM] = week_block(records)

    active = await CTS700(transport).fetch_active_week_program(at(2, 12, 0))

    assert active == records[1]
    assert transport.reads == [(573, 70)]


async def test_wraps_to_final_record(transport: FakeTransport) -> None:
    records = [
        WeekScheduleRecord(2, 8, 0, 20.0, 48.0, 0, 40),
        WeekScheduleRecord(6, 18, 0, 22.0, 52.0, 0, 60),
    ]
    transport.registers[Register.FIRST_WEEK_PROGRAM] = week_block(records)

    active = await CTS700(transport).fetch_active_week_program(at(1, 6, 0))

    assert active == records[1]


async def test_empty_program_is_none(transport: FakeTransport) -> None:
    transport.registers[Register.FIRST_WEEK_PROGRAM] = week_block([])

    active = await CTS700(transport).fetch_active_week_program(at(1, 6, 0))

    assert active is None
    assert transport.reads == [(573, 70)]


async def test_reads_second_block_when_first_is_full(
    transport: FakeTransport,
) -> None:
    transport.registers[Register.FIRST_WEEK_PROGRAM] = week_block(FULL_BLOCK)
    transport.registers[Register.SECOND_WEEK_PROGRAM] = week_block([LATE_SUNDAY])

    active = await CTS700(transport).fetch_active_week_program(at(7, 23, 30))

    assert active == LATE_SUNDAY
    assert transport.reads == [(573, 70), (643, 70)]


async def test_reads_third_block_when_second_is_full(
    transport: FakeTransport,
) -> None:
    transport.registers[Register.FIRST_WEEK_PROGRAM] = week_block(FULL_BLOCK)
    transport.registers[Register.SECOND_WEEK_PROGRAM] = week_block(FULL_BLOCK)
    transport.registers[Register.THIRD_WEEK_PROGRAM] = week_block([LATE_SUNDAY])

    active = await CTS700(transport).fetch_active_week_program(at(7, 23, 30))

    assert active == LATE_SUNDAY
    assert transport.reads == [(573, 70), (643, 70), (713, 70)]


async def test_week_program_is_returned_in_controller_order(
    transport: FakeTransport,
) -> None:
    transport.registers[Register.FIRST_WEEK_PROGRAM] = week_block(FULL_BLOCK)
    transport.registers[Register.SECOND_WEEK_PROGRAM] = week_block(FULL_BLOCK)
    transport.registers[Register.THIRD_WEEK_PROGRAM] = week_block(FULL_BLOCK)

    records = await CTS700(transport).fetch_week_program()

    assert records == tuple(FULL_BLOCK * 3)
    assert len(transport.reads) == 3


def test_parse_stops_at_week_day_zero() -> None:
    first = WeekScheduleRecord(3, 6, 15, 21.0, 45.0, 0, 30)
    unused = WeekScheduleRecord(0, 0, 0, 0.0, 0.0, 0, 0)
    after_gap = WeekScheduleRecord(4, 7, 0, 22.0, 46.0, 0, 35)

    records = parse_week_program_block(week_block([first, unused, after_gap]))

    assert records == (first,)


def test_parse_decodes_signed_fields() -> None:
    record = WeekScheduleRecord(3, 6, 15, -5.5, 45.5, -1, 30)
    registers = week_block([record])

    assert registers[1] == 0x0FFF
    assert registers[2] == 0xC901
    assert parse_week_program_block(registers) == (record,)


def test_parse_only_stops_at_exactly_zero() -> None:
    negative_week_day = WeekScheduleRecord(-1, 0, 0, 20.0, 40.0, 0, 20)

    records = parse_week_program_block(week_block([negative_week_day]))

    assert records == (negative_week_day,)


def test_parse_rejects_wrong_block_size() -> None:
    with pytest.raises(InvalidRegisterValueError) as exc_info:
        parse_week_program_block([0] * 69)

    assert str(exc_info.value) == "Invalid result returned."


def test_tie_on_same_minute_returns_later_record() -> None:
    earlier = WeekScheduleRecord(2, 8, 0, 20.0, 48.0, 0, 40)
    later = WeekScheduleRecord(2, 8, 0, 21.0, 49.0, 0, 60)

    active = find_active_week_record([earlier, later], at(2, 9, 0))

    assert active is later


def test_single_record_is_active_at_any_time() -> None:
    only = WeekScheduleRecord(5, 18, 0, 22.0, 50.0, 0, 60)

    active = find_active_week_record([only], at(1, 0, 0))

    assert active is only


def test_no_records_is_none() -> None:
    assert find_active_week_record([], at(1, 0, 0)) is None


def test_selection_ignores_seconds_and_controller_order() -> None:
    later = WeekScheduleRecord(3, 8, 1, 21.0, 49.0, 0, 60)
    earlier = WeekScheduleRecord(3, 8, 0, 20.0, 48.0, 0, 40)
    monday = WeekScheduleRecord(1, 6, 0, 19.0, 47.0, 0, 30)
    records = [later, earlier, monday]

    just_before = find_active_week_record(records, at(3, 8, 0, second=59))
    on_time = find_active_week_record(records, at(3, 8, 1))

    assert just_before is earlier
    assert on_time is later
