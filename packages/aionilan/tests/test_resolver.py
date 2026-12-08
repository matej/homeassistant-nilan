"""Tests for TargetResolver; ports of test/cts700TargetResolver.test.ts and more."""

import dataclasses
import json
import math
from datetime import timedelta
from typing import Any

import pytest

from aionilan.cts700 import (
    SNAPSHOT_MAX_AGE,
    SNAPSHOT_VERSION,
    ControllerDateTime,
    ResolvedTargets,
    TargetKind,
    TargetResolver,
    TargetSource,
    UserTargets,
    WeekScheduleRecord,
    snapshot_state_equal,
)

USER = TargetSource.USER
SCHEDULE = TargetSource.SCHEDULE
USER_TARGETS = UserTargets(room_temperature=23.0, dhw_temperature=48.0)
SUNDAY_NIGHT = WeekScheduleRecord(7, 23, 0, 22.0, 50.0, 0, 55)
CONTROLLER_TIME = ControllerDateTime(0, 5, 23, 16, 7, 8, 26)


def override_snapshot(
    saved_at: ControllerDateTime = CONTROLLER_TIME,
) -> dict[str, Any]:
    """Return a snapshot with a room override on SUNDAY_NIGHT, like the plugin tests."""
    resolver = TargetResolver()
    resolver.resolve_automatic_targets(USER_TARGETS, SUNDAY_NIGHT)
    resolver.mark_user_override(TargetKind.ROOM, 23.0)
    snapshot = resolver.create_snapshot(saved_at)
    assert snapshot is not None
    return snapshot


def restores(value: object, now: ControllerDateTime) -> bool:
    """Restore `value` into a new resolver with SUNDAY_NIGHT and USER_TARGETS."""
    return TargetResolver().restore_snapshot(value, now, SUNDAY_NIGHT, USER_TARGETS)


def test_defaults_to_schedule_after_startup() -> None:
    targets = TargetResolver().resolve_automatic_targets(USER_TARGETS, SUNDAY_NIGHT)

    assert targets == ResolvedTargets(22.0, 50.0, SCHEDULE, SCHEDULE)


def test_keeps_explicit_override_until_schedule_record_changes() -> None:
    resolver = TargetResolver()
    resolver.resolve_automatic_targets(USER_TARGETS, SUNDAY_NIGHT)
    resolver.mark_user_override(TargetKind.ROOM, 23.0)
    monday_morning = dataclasses.replace(
        SUNDAY_NIGHT,
        week_day=1,
        hour=6,
        temperature=21.0,
    )

    overridden = resolver.resolve_automatic_targets(USER_TARGETS, SUNDAY_NIGHT)
    next_record = resolver.resolve_automatic_targets(USER_TARGETS, monday_morning)
    snapshot = resolver.create_snapshot(CONTROLLER_TIME)

    assert overridden == ResolvedTargets(23.0, 50.0, USER, SCHEDULE)
    assert next_record == ResolvedTargets(21.0, 50.0, SCHEDULE, SCHEDULE)
    assert snapshot is None


def test_detects_independent_user_register_changes() -> None:
    resolver = TargetResolver()
    resolver.resolve_automatic_targets(USER_TARGETS, SUNDAY_NIGHT)
    changed = UserTargets(room_temperature=24.0, dhw_temperature=52.0)

    targets = resolver.resolve_automatic_targets(changed, SUNDAY_NIGHT)

    assert targets == ResolvedTargets(24.0, 52.0, USER, USER)


def test_falls_back_to_user_targets_without_schedule() -> None:
    targets = TargetResolver().resolve_automatic_targets(USER_TARGETS, None)

    assert targets == ResolvedTargets(23.0, 48.0, USER, USER)


def test_restores_recent_override_when_unchanged() -> None:
    resolver = TargetResolver()
    five_minutes_later = dataclasses.replace(CONTROLLER_TIME, minute=10)

    restored = resolver.restore_snapshot(
        override_snapshot(),
        five_minutes_later,
        SUNDAY_NIGHT,
        USER_TARGETS,
    )
    targets = resolver.resolve_automatic_targets(USER_TARGETS, SUNDAY_NIGHT)

    assert restored
    assert targets == ResolvedTargets(23.0, 50.0, USER, SCHEDULE)


def test_rejects_stale_changed_or_malformed_snapshots() -> None:
    snapshot = override_snapshot()
    no_override = {
        **snapshot,
        "user_overrides": {"room_temperature": False, "dhw_temperature": False},
    }
    sixteen_minutes_later = dataclasses.replace(CONTROLLER_TIME, minute=21)
    changed_schedule = dataclasses.replace(SUNDAY_NIGHT, hour=22)
    changed_targets = dataclasses.replace(USER_TARGETS, room_temperature=24.0)

    assert not restores(snapshot, sixteen_minutes_later)
    assert not TargetResolver().restore_snapshot(
        snapshot,
        CONTROLLER_TIME,
        changed_schedule,
        USER_TARGETS,
    )
    assert not TargetResolver().restore_snapshot(
        snapshot,
        CONTROLLER_TIME,
        SUNDAY_NIGHT,
        changed_targets,
    )
    assert not restores({"version": 1}, CONTROLLER_TIME)
    assert not restores(no_override, CONTROLLER_TIME)


def test_rejects_backwards_time_or_impossible_date() -> None:
    snapshot = override_snapshot()
    one_minute_earlier = dataclasses.replace(CONTROLLER_TIME, minute=4)
    thirtieth_of_february = dataclasses.replace(CONTROLLER_TIME, day=30, month=2)

    assert not restores(snapshot, one_minute_earlier)
    assert not restores(snapshot, thirtieth_of_february)


def test_restores_across_midnight() -> None:
    before_midnight = dataclasses.replace(CONTROLLER_TIME, minute=55)
    after_midnight = dataclasses.replace(
        CONTROLLER_TIME,
        minute=5,
        hour=0,
        day=17,
        week_day=1,
    )

    assert restores(override_snapshot(before_midnight), after_midnight)


def test_no_snapshot_without_active_override() -> None:
    resolver = TargetResolver()
    resolver.resolve_automatic_targets(USER_TARGETS, SUNDAY_NIGHT)

    assert resolver.create_snapshot(CONTROLLER_TIME) is None


def test_snapshot_format_survives_json() -> None:
    snapshot = override_snapshot()

    assert snapshot == {
        "version": 1,
        "saved_at": {
            "second": 0,
            "minute": 5,
            "hour": 23,
            "day": 16,
            "week_day": 7,
            "month": 8,
            "year": 26,
        },
        "schedule": {
            "week_day": 7,
            "hour": 23,
            "minute": 0,
            "temperature": 22.0,
            "dhw_temperature": 50.0,
            "flags": 0,
            "fan_speed": 55,
        },
        "user_targets": {"room_temperature": 23.0, "dhw_temperature": 48.0},
        "user_overrides": {"room_temperature": True, "dhw_temperature": False},
    }
    assert SNAPSHOT_VERSION == 1
    assert restores(json.loads(json.dumps(snapshot)), CONTROLLER_TIME)


def test_exactly_fifteen_minutes_is_accepted() -> None:
    snapshot = override_snapshot()
    fifteen_minutes_later = dataclasses.replace(CONTROLLER_TIME, minute=20)
    one_second_more = dataclasses.replace(CONTROLLER_TIME, minute=20, second=1)

    assert timedelta(minutes=15) == SNAPSHOT_MAX_AGE
    assert restores(snapshot, fifteen_minutes_later)
    assert not restores(snapshot, one_second_more)


def test_integral_floats_are_integers_like_in_javascript() -> None:
    snapshot = override_snapshot()
    snapshot["version"] = 1.0
    snapshot["saved_at"]["minute"] = 5.0
    snapshot["schedule"]["fan_speed"] = 55.0

    assert restores(snapshot, CONTROLLER_TIME)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("version",), True),
        (("version",), 2),
        (("saved_at",), "2026-08-16 23:05:00"),
        (("saved_at", "minute"), True),
        (("saved_at", "minute"), 5.5),
        (("saved_at", "month"), 13),
        (("schedule",), None),
        (("schedule", "flags"), 256),
        (("schedule", "fan_speed"), None),
        (("schedule", "temperature"), math.nan),
        (("schedule", "dhw_temperature"), 65.5),
        (("schedule", "dhw_temperature"), 9.5),
        (("user_targets",), []),
        (("user_targets", "room_temperature"), "23"),
        (("user_targets", "room_temperature"), True),
        (("user_targets", "dhw_temperature"), math.inf),
        (("user_overrides",), None),
        (("user_overrides", "room_temperature"), 1),
    ],
)
def test_rejects_invalid_fields(path: tuple[str, ...], value: object) -> None:
    snapshot = override_snapshot()
    parent = snapshot
    for key in path[:-1]:
        parent = parent[key]
    parent[path[-1]] = value

    assert not restores(snapshot, CONTROLLER_TIME)


@pytest.mark.parametrize(
    "value",
    [None, [], "snapshot", 42, 1.5, {"version": 1, "saved_at": [1, 2]}],
)
def test_restore_never_raises_for_junk(value: object) -> None:
    assert not restores(value, CONTROLLER_TIME)


def test_restores_week_program_hot_water_up_to_65_degrees() -> None:
    # A week-program entry takes 10 to 65 °C hot water, like the user register.
    hot = dataclasses.replace(SUNDAY_NIGHT, dhw_temperature=65.0)
    resolver = TargetResolver()
    resolver.resolve_automatic_targets(USER_TARGETS, hot)
    resolver.mark_user_override(TargetKind.ROOM, 23.0)
    snapshot = resolver.create_snapshot(CONTROLLER_TIME)
    assert snapshot is not None

    restored = TargetResolver()
    stored = json.loads(json.dumps(snapshot))

    assert restored.restore_snapshot(stored, CONTROLLER_TIME, hot, USER_TARGETS)
    targets = restored.resolve_automatic_targets(USER_TARGETS, hot)
    assert targets == ResolvedTargets(23.0, 65.0, USER, SCHEDULE)


@pytest.mark.parametrize(
    ("schedule", "user_targets"),
    [
        (dataclasses.replace(SUNDAY_NIGHT, dhw_temperature=70.0), USER_TARGETS),
        (dataclasses.replace(SUNDAY_NIGHT, fan_speed=120), USER_TARGETS),
        (dataclasses.replace(SUNDAY_NIGHT, temperature=55.0), USER_TARGETS),
        (dataclasses.replace(SUNDAY_NIGHT, hour=24), USER_TARGETS),
        (SUNDAY_NIGHT, UserTargets(room_temperature=23.0, dhw_temperature=70.0)),
    ],
)
def test_no_snapshot_that_could_not_be_restored(
    schedule: WeekScheduleRecord, user_targets: UserTargets
) -> None:
    resolver = TargetResolver()
    resolver.resolve_automatic_targets(user_targets, schedule)
    resolver.mark_user_override(TargetKind.ROOM, 23.0)

    assert resolver.create_snapshot(CONTROLLER_TIME) is None


def test_restore_requires_a_current_schedule_record() -> None:
    restored = TargetResolver().restore_snapshot(
        override_snapshot(),
        CONTROLLER_TIME,
        None,
        USER_TARGETS,
    )

    assert not restored


def test_failed_restore_leaves_resolver_untouched() -> None:
    resolver = TargetResolver()
    resolver.resolve_automatic_targets(USER_TARGETS, SUNDAY_NIGHT)
    sixteen_minutes_later = dataclasses.replace(CONTROLLER_TIME, minute=21)

    restored = resolver.restore_snapshot(
        override_snapshot(),
        sixteen_minutes_later,
        SUNDAY_NIGHT,
        USER_TARGETS,
    )
    targets = resolver.resolve_automatic_targets(USER_TARGETS, SUNDAY_NIGHT)

    assert not restored
    assert targets == ResolvedTargets(22.0, 50.0, SCHEDULE, SCHEDULE)


def test_snapshot_state_equal_ignores_saved_at() -> None:
    snapshot = override_snapshot()
    later = override_snapshot(dataclasses.replace(CONTROLLER_TIME, minute=9))
    both_overridden = {
        **snapshot,
        "user_overrides": {"room_temperature": True, "dhw_temperature": True},
    }

    assert snapshot_state_equal(later, snapshot)
    assert not snapshot_state_equal(both_overridden, snapshot)
    assert not snapshot_state_equal(None, snapshot)
    assert not snapshot_state_equal([snapshot], snapshot)


def test_use_user_targets_clears_overrides() -> None:
    resolver = TargetResolver()
    resolver.resolve_automatic_targets(USER_TARGETS, SUNDAY_NIGHT)
    resolver.mark_user_override(TargetKind.ROOM, 23.0)

    manual = resolver.use_user_targets(USER_TARGETS)
    snapshot = resolver.create_snapshot(CONTROLLER_TIME)
    automatic = resolver.resolve_automatic_targets(USER_TARGETS, SUNDAY_NIGHT)

    assert manual == ResolvedTargets(23.0, 48.0, USER, USER)
    assert snapshot is None
    assert automatic == ResolvedTargets(22.0, 50.0, SCHEDULE, SCHEDULE)


def test_override_marked_before_the_first_poll_is_kept() -> None:
    resolver = TargetResolver()
    resolver.mark_user_override(TargetKind.DHW, 48.0)

    targets = resolver.resolve_automatic_targets(USER_TARGETS, SUNDAY_NIGHT)

    assert targets == ResolvedTargets(22.0, 48.0, SCHEDULE, USER)


def test_marked_value_is_not_detected_again_and_is_saved() -> None:
    resolver = TargetResolver()
    resolver.resolve_automatic_targets(USER_TARGETS, SUNDAY_NIGHT)
    resolver.mark_user_override(TargetKind.DHW, 45.0)
    written = dataclasses.replace(USER_TARGETS, dhw_temperature=45.0)

    targets = resolver.resolve_automatic_targets(written, SUNDAY_NIGHT)
    snapshot = resolver.create_snapshot(CONTROLLER_TIME)

    assert targets == ResolvedTargets(22.0, 45.0, SCHEDULE, USER)
    assert snapshot is not None
    assert snapshot["user_targets"] == {
        "room_temperature": 23.0,
        "dhw_temperature": 45.0,
    }
    assert snapshot["user_overrides"] == {
        "room_temperature": False,
        "dhw_temperature": True,
    }
