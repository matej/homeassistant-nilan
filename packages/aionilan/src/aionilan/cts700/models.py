"""Enums and frozen dataclasses of the CTS 700 data model.

Temperatures are degrees Celsius as ``float``; percentages are ``int``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum, StrEnum

from .codec import js_round


class PauseOption(IntEnum):
    """Pause register 4727 (Data:81-90): bit 0 ventilation, bit 1 hot water."""

    DISABLED = 0
    VENTILATION = 1
    DHW = 2
    ALL = 3


class VentilationMode(IntEnum):
    """Forced operation mode, register 2402 (Data:92-99)."""

    AUTO = 0
    COOLING = 1
    HEATING = 2


class OperationMode(IntEnum):
    """Current regulation mode, register 5432 (Data:101-112)."""

    UNDEFINED = 0
    COOLING = 1
    HEATING = 2
    VENTILATION = 3
    DHW = 4


class SystemWorkingMode(IntEnum):
    """System working mode, register 1047 (Data:114-121)."""

    IDLE = 0
    AUTO = 1
    EXTENDED_OPERATE = 2
    MANUAL = 3
    LON = 4
    SERVICE = 5


class TargetKind(StrEnum):
    """A temperature target that the week schedule can drive."""

    ROOM = "room_temperature"
    DHW = "dhw_temperature"


class TargetSource(StrEnum):
    """Where a displayed temperature target comes from."""

    SCHEDULE = "schedule"
    USER = "user"


@dataclass(frozen=True, slots=True)
class Metadata:
    """Controller identity (Data:123-129)."""

    mac_address: str  # "00:11:22:33:44:55", upper-case hex, colon separated
    software_version: str  # for example "4.515.1" (minor.middle.major, as displayed)


@dataclass(frozen=True, slots=True)
class ControllerDateTime:
    """Controller clock (Data:176-191).

    `year` is two digits, 2000-based. `week_day` is 1..7.
    """

    second: int
    minute: int
    hour: int
    day: int
    week_day: int
    month: int
    year: int

    def as_dict(self) -> dict[str, int]:
        """Return the fields keyed by field name, in declaration order."""
        return {
            "second": self.second,
            "minute": self.minute,
            "hour": self.hour,
            "day": self.day,
            "week_day": self.week_day,
            "month": self.month,
            "year": self.year,
        }

    def to_datetime(self) -> datetime | None:
        """Return a naive datetime, or None when the fields are not a real date."""
        try:
            return datetime(
                2000 + self.year,
                self.month,
                self.day,
                self.hour,
                self.minute,
                self.second,
            )
        except (ValueError, OverflowError, TypeError):
            return None


@dataclass(frozen=True, slots=True)
class WeekScheduleRecord:
    """One week-program record (Data:193-209)."""

    week_day: int  # 1..7
    hour: int
    minute: int
    temperature: float  # room target
    dhw_temperature: float
    flags: int  # signed byte, not interpreted
    fan_speed: int  # percent

    def as_dict(self) -> dict[str, int | float]:
        """Return the fields keyed like the snapshot format of TargetResolver."""
        return {
            "week_day": self.week_day,
            "hour": self.hour,
            "minute": self.minute,
            "temperature": self.temperature,
            "dhw_temperature": self.dhw_temperature,
            "flags": self.flags,
            "fan_speed": self.fan_speed,
        }


@dataclass(frozen=True, slots=True)
class FilterStatus:
    """Time-based filter state, derived exactly as the plugin does (Acc:475-492)."""

    replacement_interval_days: int  # 30..360
    elapsed_days: int  # 0..360
    remaining_days: int  # max(0, interval - elapsed)
    life_percent: int  # js_round(remaining / interval * 100), 0..100
    change_due: bool  # elapsed >= interval


@dataclass(frozen=True, slots=True)
class Readings:
    """Sensor values of one poll (Data:151-173)."""

    room_temperature: float  # 5088
    outdoor_temperature: float  # 5152
    panel_temperature: float  # 4713
    humidity: int  # 4716, 0..100
    inlet_fan_output: int | None  # 4699, 0..100, None = unavailable
    inlet_filter_replacement_interval: int | None  # 1326
    inlet_filter_elapsed_days: int | None  # 1328
    outlet_filter_replacement_interval: int | None  # 1327
    outlet_filter_elapsed_days: int | None  # 1329
    dhw_tank_top_temperature: float  # 5162
    controller_time: ControllerDateTime  # 4722

    @property
    def inlet_filter(self) -> FilterStatus | None:
        """Inlet filter state; None when either inlet counter is None."""
        return filter_status(
            self.inlet_filter_elapsed_days, self.inlet_filter_replacement_interval
        )

    @property
    def outlet_filter(self) -> FilterStatus | None:
        """Outlet filter state; None when either outlet counter is None."""
        return filter_status(
            self.outlet_filter_elapsed_days, self.outlet_filter_replacement_interval
        )


@dataclass(frozen=True, slots=True)
class Settings:
    """User settings and controller modes of one poll (Data:132-149)."""

    system_working_mode: SystemWorkingMode | None  # 1047, None = unavailable
    pause: PauseOption  # 4727
    fan_speed: int  # 4747, user target, 0..100
    room_temperature_setpoint: float  # 4746, user register
    dhw_temperature_setpoint: float  # 5548, user register
    ventilation_mode: VentilationMode  # 2402
    operation_mode: OperationMode  # 5432

    @property
    def ventilation_paused(self) -> bool:
        """True when the pause is VENTILATION or ALL."""
        return self.pause in {PauseOption.VENTILATION, PauseOption.ALL}

    @property
    def dhw_paused(self) -> bool:
        """True when the pause is DHW or ALL."""
        return self.pause in {PauseOption.DHW, PauseOption.ALL}


@dataclass(frozen=True, slots=True)
class UserTargets:
    """Temperature targets in the user registers (Resolver:8-11)."""

    room_temperature: float
    dhw_temperature: float


@dataclass(frozen=True, slots=True)
class ResolvedTargets:
    """Displayed temperature targets and where they come from (Resolver:16-18)."""

    room_temperature: float
    dhw_temperature: float
    room_source: TargetSource
    dhw_source: TargetSource


def filter_status(
    elapsed_days: int | None, replacement_interval: int | None
) -> FilterStatus | None:
    """Derive the time-based filter state behind Readings.inlet_filter/outlet_filter.

    Return None when either counter is None or the interval is not positive.
    """
    if (
        elapsed_days is None
        or replacement_interval is None
        or replacement_interval <= 0
    ):
        return None
    remaining_days = max(0, replacement_interval - elapsed_days)
    return FilterStatus(
        replacement_interval_days=replacement_interval,
        elapsed_days=elapsed_days,
        remaining_days=remaining_days,
        life_percent=js_round(remaining_days / replacement_interval * 100),
        change_due=elapsed_days >= replacement_interval,
    )
