"""Week-schedule target resolution and its snapshot format.

Port of the plugin's CTS700TargetResolver. Pure and synchronous: no I/O.
"""

from __future__ import annotations

import dataclasses
from datetime import timedelta
from enum import Enum
from typing import Any, Final

from .const import (
    DHW_SETPOINT_MAX,
    DHW_SETPOINT_MIN,
    ROOM_SETPOINT_MAX,
    ROOM_SETPOINT_MIN,
)
from .models import (
    ControllerDateTime,
    ResolvedTargets,
    TargetKind,
    TargetSource,
    UserTargets,
    WeekScheduleRecord,
)

SNAPSHOT_VERSION: Final = 1
SNAPSHOT_MAX_AGE: Final = timedelta(minutes=15)

type ResolverSnapshot = dict[str, Any]  # JSON-serializable, see TargetResolver

type _IntFields = tuple[tuple[str, int, int], ...]

_DATETIME_FIELDS: Final[_IntFields] = (
    ("second", 0, 59),
    ("minute", 0, 59),
    ("hour", 0, 23),
    ("day", 1, 31),
    ("week_day", 1, 7),
    ("month", 1, 12),
    ("year", 0, 38),
)
_SCHEDULE_INT_FIELDS: Final[_IntFields] = (
    ("week_day", 1, 7),
    ("hour", 0, 23),
    ("minute", 0, 59),
    ("flags", -128, 255),
    ("fan_speed", 0, 100),
)


class _Unset(Enum):
    """Marker for "no schedule state yet" (the plugin's undefined)."""

    UNSET = 0


_UNSET: Final = _Unset.UNSET


class TargetResolver:
    """Track which temperature targets are user overrides of the week schedule.

    In AUTO working mode the CTS 700 does not report whether the week schedule or a
    temporary user override is in control. A successful user write, or a change of a
    user register made on the panel or by another client, overrides the active
    schedule record until the record changes. The room and hot-water targets are
    tracked independently. Pure and synchronous; no I/O.

    The snapshot is a JSON-serializable dict with exactly these keys::

        {
            "version": 1,
            "saved_at": {"second": 0, "minute": 5, "hour": 23, "day": 16,
                         "week_day": 7, "month": 8, "year": 26},
            "schedule": {"week_day": 7, "hour": 23, "minute": 0,
                         "temperature": 22.0, "dhw_temperature": 50.0,
                         "flags": 0, "fan_speed": 55},
            "user_targets": {"room_temperature": 23.0, "dhw_temperature": 48.0},
            "user_overrides": {"room_temperature": true, "dhw_temperature": false},
        }
    """

    def __init__(self) -> None:
        """Start without schedule state and without overrides."""
        self._previous_schedule: WeekScheduleRecord | _Unset | None = _UNSET
        self._previous_user_targets: UserTargets | None = None
        self._overrides: dict[TargetKind, bool] = dict.fromkeys(TargetKind, False)

    def mark_user_override(self, target: TargetKind, value: float) -> None:
        """Record an explicit user write that succeeded (Resolver:36-41).

        Call it only after the write succeeded, with the value written.
        """
        kind = TargetKind(target)
        self._overrides[kind] = True
        previous = self._previous_user_targets
        if previous is not None:
            self._previous_user_targets = _with_target(previous, kind, value)

    def use_user_targets(self, user_targets: UserTargets) -> ResolvedTargets:
        """Return the user targets when the schedule does not apply (Resolver:82-90).

        Forget the schedule state and the overrides; both sources are USER.
        """
        self._previous_schedule = _UNSET
        self._previous_user_targets = user_targets
        self._overrides = dict.fromkeys(TargetKind, False)
        return _user_resolved(user_targets)

    def resolve_automatic_targets(
        self, user_targets: UserTargets, schedule: WeekScheduleRecord | None
    ) -> ResolvedTargets:
        """Resolve the displayed targets while the controller is in AUTO.

        Port of Resolver:92-121. A changed schedule record clears the overrides, and a
        user target that differs from the previous call becomes an override. Without
        a schedule record the user targets are returned and the overrides are kept.
        """
        previous = self._previous_schedule
        if previous is not _UNSET and schedule != previous:
            self._overrides = dict.fromkeys(TargetKind, False)
        self._detect_changed_user_targets(user_targets)
        self._previous_schedule = schedule
        self._previous_user_targets = user_targets
        if schedule is None:
            return _user_resolved(user_targets)
        room_user = self._overrides[TargetKind.ROOM]
        dhw_user = self._overrides[TargetKind.DHW]
        room = user_targets.room_temperature if room_user else schedule.temperature
        dhw = user_targets.dhw_temperature if dhw_user else schedule.dhw_temperature
        return ResolvedTargets(
            room_temperature=room,
            dhw_temperature=dhw,
            room_source=TargetSource.USER if room_user else TargetSource.SCHEDULE,
            dhw_source=TargetSource.USER if dhw_user else TargetSource.SCHEDULE,
        )

    def create_snapshot(self, saved_at: ControllerDateTime) -> ResolverSnapshot | None:
        """Return a snapshot for persistence (Resolver:43-56).

        Return None when there is no schedule record, no user targets yet, no
        active override, or when restore_snapshot would reject the result, for
        example a schedule record or user target outside the documented ranges.
        """
        schedule = self._previous_schedule
        targets = self._previous_user_targets
        if (
            schedule is _UNSET
            or schedule is None
            or targets is None
            or not any(self._overrides.values())
        ):
            return None
        snapshot: ResolverSnapshot = {
            "version": SNAPSHOT_VERSION,
            "saved_at": saved_at.as_dict(),
            "schedule": schedule.as_dict(),
            "user_targets": {
                "room_temperature": targets.room_temperature,
                "dhw_temperature": targets.dhw_temperature,
            },
            "user_overrides": {
                "room_temperature": self._overrides[TargetKind.ROOM],
                "dhw_temperature": self._overrides[TargetKind.DHW],
            },
        }
        # A snapshot that restore_snapshot would reject is never worth saving: it
        # could only be discarded as malformed after a restart.
        if _parse_snapshot(snapshot) is None:
            return None
        return snapshot

    def restore_snapshot(
        self,
        value: object,
        current_time: ControllerDateTime,
        current_schedule: WeekScheduleRecord | None,
        current_user_targets: UserTargets,
    ) -> bool:
        """Validate and adopt a stored snapshot (Resolver:58-80).

        Return False and leave the resolver untouched for anything malformed, stale,
        saved in the future, or not matching the current schedule record and user
        targets. Never raises, whatever `value` is.
        """
        snapshot = _parse_snapshot(value)
        if (
            snapshot is None
            or current_schedule is None
            or snapshot.schedule != current_schedule
            or snapshot.user_targets != current_user_targets
            or not _is_recent(snapshot.saved_at, current_time)
        ):
            return False
        self._previous_schedule = current_schedule
        self._previous_user_targets = current_user_targets
        self._overrides.update(snapshot.overrides)
        return True

    def _detect_changed_user_targets(self, user_targets: UserTargets) -> None:
        """Mark targets whose user register changed as overridden (Resolver:123-133)."""
        previous = self._previous_user_targets
        if previous is None:
            return
        if user_targets.room_temperature != previous.room_temperature:
            self._overrides[TargetKind.ROOM] = True
        if user_targets.dhw_temperature != previous.dhw_temperature:
            self._overrides[TargetKind.DHW] = True


def snapshot_state_equal(existing: object, snapshot: ResolverSnapshot) -> bool:
    """Return True when `existing` is a dict equal to `snapshot`, ignoring "saved_at".

    Port of Acc:555-564. Never raises.
    """
    if not isinstance(existing, dict):
        return False
    return _without_saved_at(existing) == _without_saved_at(snapshot)


@dataclasses.dataclass(frozen=True, slots=True)
class _Snapshot:
    """The validated content of a stored snapshot."""

    saved_at: ControllerDateTime
    schedule: WeekScheduleRecord
    user_targets: UserTargets
    overrides: dict[TargetKind, bool]


def _user_resolved(user_targets: UserTargets) -> ResolvedTargets:
    """Return the user targets with both sources USER."""
    return ResolvedTargets(
        room_temperature=user_targets.room_temperature,
        dhw_temperature=user_targets.dhw_temperature,
        room_source=TargetSource.USER,
        dhw_source=TargetSource.USER,
    )


def _with_target(targets: UserTargets, kind: TargetKind, value: float) -> UserTargets:
    """Return `targets` with the target of `kind` replaced by `value`."""
    if kind is TargetKind.ROOM:
        return dataclasses.replace(targets, room_temperature=value)
    return dataclasses.replace(targets, dhw_temperature=value)


def _without_saved_at(snapshot: dict[Any, Any]) -> dict[Any, Any]:
    """Return a shallow copy of `snapshot` without the "saved_at" key."""
    return {key: item for key, item in snapshot.items() if key != "saved_at"}


def _parse_snapshot(value: object) -> _Snapshot | None:
    """Return the validated snapshot content, or None (Resolver:148-209)."""
    if not isinstance(value, dict) or _as_int(value.get("version")) != SNAPSHOT_VERSION:
        return None
    saved_at = _parse_datetime(value.get("saved_at"))
    schedule = _parse_schedule(value.get("schedule"))
    user_targets = _parse_user_targets(value.get("user_targets"))
    overrides = _parse_overrides(value.get("user_overrides"))
    if (
        saved_at is None
        or schedule is None
        or user_targets is None
        or overrides is None
    ):
        return None
    return _Snapshot(saved_at, schedule, user_targets, overrides)


def _parse_datetime(value: object) -> ControllerDateTime | None:
    """Return the controller time stored in a snapshot, or None if invalid."""
    fields = _parse_int_fields(value, _DATETIME_FIELDS)
    return None if fields is None else ControllerDateTime(**fields)


def _parse_schedule(value: object) -> WeekScheduleRecord | None:
    """Return the schedule record stored in a snapshot, or None if invalid."""
    fields = _parse_int_fields(value, _SCHEDULE_INT_FIELDS)
    if fields is None or not isinstance(value, dict):
        return None
    # Same ranges as the user targets: a week-program entry takes 10 to 65 °C hot
    # water, like the user register (the plugin's 60 °C limit here was too low).
    temperature = _as_number(
        value.get("temperature"), ROOM_SETPOINT_MIN, ROOM_SETPOINT_MAX
    )
    dhw_temperature = _as_number(
        value.get("dhw_temperature"), DHW_SETPOINT_MIN, DHW_SETPOINT_MAX
    )
    if temperature is None or dhw_temperature is None:
        return None
    return WeekScheduleRecord(
        week_day=fields["week_day"],
        hour=fields["hour"],
        minute=fields["minute"],
        temperature=temperature,
        dhw_temperature=dhw_temperature,
        flags=fields["flags"],
        fan_speed=fields["fan_speed"],
    )


def _parse_user_targets(value: object) -> UserTargets | None:
    """Return the user targets stored in a snapshot, or None if invalid."""
    if not isinstance(value, dict):
        return None
    room = _as_number(
        value.get("room_temperature"), ROOM_SETPOINT_MIN, ROOM_SETPOINT_MAX
    )
    dhw = _as_number(value.get("dhw_temperature"), DHW_SETPOINT_MIN, DHW_SETPOINT_MAX)
    if room is None or dhw is None:
        return None
    return UserTargets(room_temperature=room, dhw_temperature=dhw)


def _parse_overrides(value: object) -> dict[TargetKind, bool] | None:
    """Return the override flags, or None unless both are bool and one is set."""
    if not isinstance(value, dict):
        return None
    room = value.get("room_temperature")
    dhw = value.get("dhw_temperature")
    if not isinstance(room, bool) or not isinstance(dhw, bool) or not (room or dhw):
        return None
    return {TargetKind.ROOM: room, TargetKind.DHW: dhw}


def _parse_int_fields(value: object, fields: _IntFields) -> dict[str, int] | None:
    """Return the named integer fields of a dict, or None if any is invalid."""
    if not isinstance(value, dict):
        return None
    result: dict[str, int] = {}
    for key, minimum, maximum in fields:
        number = _as_int(value.get(key))
        if number is None or not minimum <= number <= maximum:
            return None
        result[key] = number
    return result


def _as_int(value: object) -> int | None:
    """Return an integral number as int (like Number.isInteger); bool is not one."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def _as_number(value: object, minimum: float, maximum: float) -> float | None:
    """Return a number within the bounds as float; bool, NaN and infinity are not."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    if not minimum <= value <= maximum:
        return None
    return float(value)


def _is_recent(saved_at: ControllerDateTime, now: ControllerDateTime) -> bool:
    """Return True when `now` is 0 to 15 minutes after `saved_at`, both real dates."""
    saved = saved_at.to_datetime()
    current = now.to_datetime()
    if saved is None or current is None:
        return False
    return timedelta(0) <= current - saved <= SNAPSHOT_MAX_AGE
