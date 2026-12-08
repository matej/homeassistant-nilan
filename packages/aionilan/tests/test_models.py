"""Tests for the CTS 700 data model."""

import dataclasses
from datetime import datetime

import pytest

from aionilan.cts700 import (
    ControllerDateTime,
    FilterStatus,
    Metadata,
    OperationMode,
    PauseOption,
    Readings,
    Settings,
    SystemWorkingMode,
    TargetKind,
    TargetSource,
    VentilationMode,
    WeekScheduleRecord,
    filter_status,
)

TIME = ControllerDateTime(30, 45, 14, 16, 7, 8, 26)


@pytest.mark.parametrize(
    ("elapsed", "interval", "expected"),
    [
        (59, 90, FilterStatus(90, 59, 31, 34, False)),
        (90, 90, FilterStatus(90, 90, 0, 0, True)),
        (0, 90, FilterStatus(90, 0, 90, 100, False)),
        (100, 90, FilterStatus(90, 100, 0, 0, True)),
        (None, 90, None),
        (59, None, None),
        (0, 0, None),
    ],
)
def test_filter_status(
    elapsed: int | None,
    interval: int | None,
    expected: FilterStatus | None,
) -> None:
    assert filter_status(elapsed, interval) == expected


def test_readings_derive_filter_status() -> None:
    readings = Readings(
        room_temperature=21.0,
        outdoor_temperature=-5.0,
        panel_temperature=20.0,
        humidity=48,
        inlet_fan_output=60,
        inlet_filter_replacement_interval=90,
        inlet_filter_elapsed_days=59,
        outlet_filter_replacement_interval=90,
        outlet_filter_elapsed_days=None,
        dhw_tank_top_temperature=51.0,
        controller_time=TIME,
    )

    assert readings.inlet_filter == FilterStatus(90, 59, 31, 34, False)
    assert readings.outlet_filter is None


@pytest.mark.parametrize(
    ("pause", "ventilation_paused", "dhw_paused"),
    [
        (PauseOption.DISABLED, False, False),
        (PauseOption.VENTILATION, True, False),
        (PauseOption.DHW, False, True),
        (PauseOption.ALL, True, True),
    ],
)
def test_pause_flags(
    pause: PauseOption,
    ventilation_paused: bool,
    dhw_paused: bool,
) -> None:
    settings = Settings(
        system_working_mode=SystemWorkingMode.AUTO,
        pause=pause,
        fan_speed=60,
        room_temperature_setpoint=22.0,
        dhw_temperature_setpoint=50.0,
        ventilation_mode=VentilationMode.AUTO,
        operation_mode=OperationMode.HEATING,
    )

    assert settings.ventilation_paused is ventilation_paused
    assert settings.dhw_paused is dhw_paused


def test_controller_time_conversion() -> None:
    assert TIME.to_datetime() == datetime(2026, 8, 16, 14, 45, 30)
    assert TIME.as_dict() == {
        "second": 30,
        "minute": 45,
        "hour": 14,
        "day": 16,
        "week_day": 7,
        "month": 8,
        "year": 26,
    }


@pytest.mark.parametrize(
    "value",
    [
        ControllerDateTime(0, 0, 12, 30, 1, 2, 26),
        ControllerDateTime(0, 0, 25, 1, 1, 1, 26),
        ControllerDateTime(0, 0, 0, 1, 1, 13, 26),
        ControllerDateTime(60, 0, 0, 1, 1, 1, 26),
    ],
    ids=["30-february", "hour-25", "month-13", "second-60"],
)
def test_impossible_controller_time_is_none(value: ControllerDateTime) -> None:
    assert value.to_datetime() is None


def test_week_schedule_record_as_dict() -> None:
    record = WeekScheduleRecord(7, 23, 0, 22.0, 50.0, -1, 55)

    assert record.as_dict() == {
        "week_day": 7,
        "hour": 23,
        "minute": 0,
        "temperature": 22.0,
        "dhw_temperature": 50.0,
        "flags": -1,
        "fan_speed": 55,
    }


def test_enums_match_the_register_map() -> None:
    assert [(m.name, m.value) for m in PauseOption] == [
        ("DISABLED", 0),
        ("VENTILATION", 1),
        ("DHW", 2),
        ("ALL", 3),
    ]
    assert [(m.name, m.value) for m in VentilationMode] == [
        ("AUTO", 0),
        ("COOLING", 1),
        ("HEATING", 2),
    ]
    assert [(m.name, m.value) for m in OperationMode] == [
        ("UNDEFINED", 0),
        ("COOLING", 1),
        ("HEATING", 2),
        ("VENTILATION", 3),
        ("DHW", 4),
    ]
    assert [(m.name, m.value) for m in SystemWorkingMode] == [
        ("IDLE", 0),
        ("AUTO", 1),
        ("EXTENDED_OPERATE", 2),
        ("MANUAL", 3),
        ("LON", 4),
        ("SERVICE", 5),
    ]
    assert [kind.value for kind in TargetKind] == [
        "room_temperature",
        "dhw_temperature",
    ]
    assert [source.value for source in TargetSource] == ["schedule", "user"]


def test_dataclasses_are_frozen_and_slotted() -> None:
    metadata = Metadata(mac_address="00:11:22:33:44:55", software_version="4.515.1")

    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(metadata, "mac_address", "00:00:00:00:00:00")  # noqa: B010

    assert not hasattr(metadata, "__dict__")
