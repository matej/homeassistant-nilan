"""Tests for polling, target resolution and persistence of the coordinator."""

import logging
from dataclasses import replace
from typing import TYPE_CHECKING, Any

import pytest
from aionilan import NilanConnectionError, NilanTimeoutError
from aionilan.cts700 import TargetSource
from homeassistant.components.climate import (
    ATTR_CURRENT_TEMPERATURE,
    SERVICE_SET_TEMPERATURE,
    HVACMode,
)
from homeassistant.components.fan import ATTR_PERCENTAGE, SERVICE_SET_PERCENTAGE
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_TEMPERATURE,
    STATE_UNAVAILABLE,
    Platform,
)
from homeassistant.exceptions import HomeAssistantError

from . import (
    AUTO_SETTINGS,
    CLIMATE_ENTITY_ID,
    CONTROLLER_TIME,
    FAN_ENTITY_ID,
    READINGS,
    SCHEDULE_RECORD,
    SETTINGS,
    WATER_HEATER_ENTITY_ID,
    async_poll,
    controller_time,
    get_coordinator,
    get_state,
    log_messages,
    setup_integration,
    storage_key,
)

if TYPE_CHECKING:
    from unittest.mock import MagicMock

    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry

FAN_SPEED_SETPOINT_ENTITY_ID = "sensor.nilan_compact_p_fan_speed_setpoint"
WORKING_MODE_WARNING = (
    "System working mode is unavailable; reporting user temperature targets"
    " instead of the week schedule."
)


async def _async_setup_scheduled(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    device: MagicMock,
) -> None:
    """Set up a controller that follows its week program (Acc test:274-293)."""
    device.fetch_settings.return_value = AUTO_SETTINGS
    device.fetch_active_week_program.return_value = SCHEDULE_RECORD
    await setup_integration(hass, entry)


async def _async_set_room_temperature(hass: HomeAssistant, temperature: float) -> None:
    """Set the room temperature target through the climate entity."""
    await hass.services.async_call(
        Platform.CLIMATE,
        SERVICE_SET_TEMPERATURE,
        {ATTR_ENTITY_ID: CLIMATE_ENTITY_ID, ATTR_TEMPERATURE: temperature},
        blocking=True,
    )


async def _async_set_percentage(hass: HomeAssistant, percentage: int) -> None:
    """Set the fan speed through the fan entity."""
    await hass.services.async_call(
        Platform.FAN,
        SERVICE_SET_PERCENTAGE,
        {ATTR_ENTITY_ID: FAN_ENTITY_ID, ATTR_PERCENTAGE: percentage},
        blocking=True,
    )


def _room_target(hass: HomeAssistant) -> Any:
    """Return the room temperature target the climate entity shows."""
    return get_state(hass, CLIMATE_ENTITY_ID).attributes[ATTR_TEMPERATURE]


@pytest.mark.parametrize("schedule_option", [True])
async def test_schedule_targets_are_displayed_and_never_written(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_device: MagicMock,
) -> None:
    """Test scheduled targets are shown but never written (Acc test:274)."""
    mock_device.fetch_readings.return_value = replace(READINGS, inlet_fan_output=40)
    await _async_setup_scheduled(hass, mock_config_entry, mock_device)
    await async_poll(hass, freezer)
    await async_poll(hass, freezer)

    mock_device.fetch_active_week_program.assert_awaited_once_with(CONTROLLER_TIME)
    assert get_state(hass, FAN_ENTITY_ID).attributes[ATTR_PERCENTAGE] == 40
    assert _room_target(hass) == 20
    water_heater = get_state(hass, WATER_HEATER_ENTITY_ID)
    assert water_heater.attributes[ATTR_TEMPERATURE] == 48
    assert get_coordinator(mock_config_entry).data.schedule == SCHEDULE_RECORD
    # Polls only read: no setter of the library and no Modbus write is ever used.
    for setter in (
        mock_device.set_fan_speed,
        mock_device.set_room_temperature_setpoint,
        mock_device.set_dhw_temperature_setpoint,
        mock_device.set_ventilation_mode,
        mock_device.set_ventilation_paused,
        mock_device.set_dhw_paused,
        mock_device.reset_inlet_filter,
        mock_device.reset_outlet_filter,
    ):
        setter.assert_not_called()
    mock_client.write_register.assert_not_called()


@pytest.mark.parametrize("schedule_option", [True])
async def test_schedule_skipped_outside_auto(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test user targets are shown outside automatic working mode (Acc test:306)."""
    mock_device.fetch_active_week_program.return_value = SCHEDULE_RECORD
    await setup_integration(hass, mock_config_entry)

    mock_device.fetch_active_week_program.assert_not_awaited()
    assert get_state(hass, FAN_ENTITY_ID).attributes[ATTR_PERCENTAGE] == 60
    assert _room_target(hass) == 22
    water_heater = get_state(hass, WATER_HEATER_ENTITY_ID)
    assert water_heater.attributes[ATTR_TEMPERATURE] == 50
    assert get_coordinator(mock_config_entry).data.schedule is None


async def test_schedule_option_off_never_reads_schedule(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test the week program is not read when the schedule option is off."""
    await _async_setup_scheduled(hass, mock_config_entry, mock_device)
    await async_poll(hass, freezer)

    mock_device.fetch_active_week_program.assert_not_awaited()
    assert _room_target(hass) == 22


@pytest.mark.parametrize("schedule_option", [True])
async def test_schedule_read_once_per_controller_minute(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test the week program is read once per controller minute."""
    await _async_setup_scheduled(hass, mock_config_entry, mock_device)
    assert mock_device.fetch_active_week_program.await_count == 1

    mock_device.fetch_readings.return_value = replace(
        READINGS,
        controller_time=controller_time(second=31),
    )
    await async_poll(hass, freezer)
    assert mock_device.fetch_active_week_program.await_count == 1

    mock_device.fetch_readings.return_value = replace(
        READINGS,
        controller_time=controller_time(minute=3),
    )
    await async_poll(hass, freezer)
    assert mock_device.fetch_active_week_program.await_count == 2
    mock_device.fetch_active_week_program.assert_awaited_with(controller_time(minute=3))


@pytest.mark.parametrize("schedule_option", [True])
async def test_user_register_change_is_shown_as_override(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test a target changed on the panel replaces the scheduled one."""
    await _async_setup_scheduled(hass, mock_config_entry, mock_device)
    assert _room_target(hass) == 20

    mock_device.fetch_settings.return_value = replace(
        AUTO_SETTINGS,
        room_temperature_setpoint=24.0,
    )
    await async_poll(hass, freezer)

    assert _room_target(hass) == 24
    targets = get_coordinator(mock_config_entry).data.targets
    assert targets.room_source is TargetSource.USER
    assert targets.dhw_source is TargetSource.SCHEDULE


@pytest.mark.parametrize("schedule_option", [True])
async def test_failed_write_records_no_override(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test a rejected write is not treated as an override (Acc test:344)."""
    await _async_setup_scheduled(hass, mock_config_entry, mock_device)
    mock_device.set_room_temperature_setpoint.side_effect = NilanConnectionError(
        "Write failed."
    )

    with pytest.raises(HomeAssistantError):
        await _async_set_room_temperature(hass, 23)
    await async_poll(hass, freezer)

    assert _room_target(hass) == 20
    targets = get_coordinator(mock_config_entry).data.targets
    assert targets.room_source is TargetSource.SCHEDULE


@pytest.mark.parametrize("schedule_option", [True])
async def test_override_is_persisted_and_restored(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test a recent room temperature override survives a restart (Acc test:438)."""
    await _async_setup_scheduled(hass, mock_config_entry, mock_device)
    await _async_set_room_temperature(hass, 23)
    mock_device.fetch_settings.return_value = replace(
        AUTO_SETTINGS,
        room_temperature_setpoint=23.0,
    )
    await async_poll(hass, freezer, 2)

    key = storage_key(mock_config_entry)
    assert hass_storage[key]["version"] == 1
    assert hass_storage[key]["data"] == {
        "version": 1,
        "saved_at": {
            "second": 1,
            "minute": 2,
            "hour": 3,
            "day": 4,
            "week_day": 5,
            "month": 6,
            "year": 26,
        },
        "schedule": {
            "week_day": 5,
            "hour": 3,
            "minute": 0,
            "temperature": 20.0,
            "dhw_temperature": 48.0,
            "flags": 0,
            "fan_speed": 40,
        },
        "user_targets": {"room_temperature": 23.0, "dhw_temperature": 50.0},
        "user_overrides": {"room_temperature": True, "dhw_temperature": False},
    }

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    # The controller clock moved on by a minute while Home Assistant restarted.
    mock_device.fetch_readings.return_value = replace(
        READINGS,
        controller_time=controller_time(minute=3),
    )
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert _room_target(hass) == 23
    coordinator = get_coordinator(mock_config_entry)
    assert coordinator.restore_attempted
    assert coordinator.data.targets.room_source is TargetSource.USER


@pytest.mark.parametrize("schedule_option", [True])
async def test_checkpoint_every_five_minutes_while_override_active(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test an unchanged override is saved again after 300 s (Acc:545-552)."""
    await _async_setup_scheduled(hass, mock_config_entry, mock_device)
    await _async_set_room_temperature(hass, 23)
    mock_device.fetch_settings.return_value = replace(
        AUTO_SETTINGS,
        room_temperature_setpoint=23.0,
    )
    await async_poll(hass, freezer, 2)
    key = storage_key(mock_config_entry)
    assert hass_storage[key]["data"]["saved_at"]["minute"] == 2

    mock_device.fetch_readings.return_value = replace(
        READINGS,
        controller_time=controller_time(minute=4),
    )
    await async_poll(hass, freezer)
    assert hass_storage[key]["data"]["saved_at"]["minute"] == 2

    await async_poll(hass, freezer, 300)
    assert hass_storage[key]["data"]["saved_at"]["minute"] == 4


@pytest.mark.parametrize("schedule_option", [True])
async def test_snapshot_removed_when_schedule_record_changes(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test the next schedule record ends the override and its snapshot."""
    await _async_setup_scheduled(hass, mock_config_entry, mock_device)
    await _async_set_room_temperature(hass, 23)
    mock_device.fetch_settings.return_value = replace(
        AUTO_SETTINGS,
        room_temperature_setpoint=23.0,
    )
    await async_poll(hass, freezer, 2)
    key = storage_key(mock_config_entry)
    assert key in hass_storage

    mock_device.fetch_readings.return_value = replace(
        READINGS,
        controller_time=controller_time(hour=7, minute=0),
    )
    mock_device.fetch_active_week_program.return_value = replace(
        SCHEDULE_RECORD,
        hour=7,
        temperature=19.0,
    )
    await async_poll(hass, freezer)

    assert key not in hass_storage
    assert _room_target(hass) == 19
    targets = get_coordinator(mock_config_entry).data.targets
    assert targets.room_source is TargetSource.SCHEDULE


@pytest.mark.parametrize("schedule_option", [True])
async def test_stored_snapshot_kept_when_unloaded_before_evaluation(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_device: MagicMock,
) -> None:
    """Test a snapshot no poll has evaluated is kept (Acc test:657)."""
    key = storage_key(mock_config_entry)
    hass_storage[key] = {
        "version": 1,
        "minor_version": 1,
        "key": key,
        "data": {"version": 1},
    }
    mock_device.fetch_settings.side_effect = NilanConnectionError(
        "Temporary read failure."
    )

    await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY
    mock_client.close.assert_awaited_once()
    assert hass_storage[key]["data"] == {"version": 1}

    # Once a poll has evaluated the malformed snapshot, it is discarded.
    mock_device.fetch_settings.side_effect = None
    mock_device.fetch_settings.return_value = AUTO_SETTINGS
    mock_device.fetch_active_week_program.return_value = SCHEDULE_RECORD
    assert await hass.config_entries.async_reload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert key not in hass_storage


async def test_poll_failure_then_recovery(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    init_integration: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test entities are unavailable during a failed poll and recover (Acc test:573)."""
    mock_device.fetch_readings.side_effect = NilanConnectionError(
        "Temporary read failure."
    )
    await async_poll(hass, freezer)

    assert get_state(hass, CLIMATE_ENTITY_ID).state == STATE_UNAVAILABLE
    assert get_state(hass, FAN_ENTITY_ID).state == STATE_UNAVAILABLE

    mock_device.fetch_readings.side_effect = None
    await async_poll(hass, freezer)

    assert mock_device.fetch_readings.await_count == 3
    climate = get_state(hass, CLIMATE_ENTITY_ID)
    assert climate.state == HVACMode.HEAT_COOL
    assert climate.attributes[ATTR_CURRENT_TEMPERATURE] == 21
    assert init_integration.state is ConfigEntryState.LOADED


async def test_outage_logged_once(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
    init_integration: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test a poll outage is logged once with its reason and its end (Acc test:615)."""
    mock_device.fetch_readings.side_effect = NilanTimeoutError("Timed out.")
    await async_poll(hass, freezer)
    await async_poll(hass, freezer)

    errors = log_messages(caplog, logging.ERROR)
    assert len(errors) == 1
    assert errors[0].endswith("Timed out.")

    mock_device.fetch_readings.side_effect = None
    await async_poll(hass, freezer)

    assert len(log_messages(caplog, logging.ERROR)) == 1
    infos = log_messages(caplog, logging.INFO)
    assert any(message.endswith("data recovered") for message in infos)
    assert init_integration.state is ConfigEntryState.LOADED


@pytest.mark.parametrize("schedule_option", [True])
async def test_working_mode_unavailable_uses_user_targets_and_warns_once(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test a missing working mode falls back to user targets (Acc test:603)."""
    mock_device.fetch_settings.return_value = replace(
        SETTINGS,
        system_working_mode=None,
    )
    await setup_integration(hass, mock_config_entry)
    await async_poll(hass, freezer)

    mock_device.fetch_active_week_program.assert_not_awaited()
    assert _room_target(hass) == 22
    assert log_messages(caplog, logging.WARNING) == [WORKING_MODE_WARNING]


@pytest.mark.parametrize("schedule_option", [True])
async def test_unreadable_working_mode_keeps_override(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test one unreadable working mode neither ends nor forgets an override."""
    await _async_setup_scheduled(hass, mock_config_entry, mock_device)
    await _async_set_room_temperature(hass, 23)
    user_settings = replace(AUTO_SETTINGS, room_temperature_setpoint=23.0)
    mock_device.fetch_settings.return_value = user_settings
    await async_poll(hass, freezer, 2)
    key = storage_key(mock_config_entry)
    assert key in hass_storage

    mock_device.fetch_settings.return_value = replace(
        user_settings,
        system_working_mode=None,
    )
    await async_poll(hass, freezer)

    assert _room_target(hass) == 23
    coordinator = get_coordinator(mock_config_entry)
    assert coordinator.data.schedule is None
    assert coordinator.data.targets.room_source is TargetSource.USER
    assert key in hass_storage

    mock_device.fetch_settings.return_value = user_settings
    await async_poll(hass, freezer)

    assert _room_target(hass) == 23
    targets = get_coordinator(mock_config_entry).data.targets
    assert targets.room_source is TargetSource.USER
    assert targets.dhw_source is TargetSource.SCHEDULE
    assert key in hass_storage


@pytest.mark.parametrize("schedule_option", [True])
async def test_snapshot_kept_until_working_mode_is_readable(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test a restart while the working mode is unreadable keeps the snapshot."""
    await _async_setup_scheduled(hass, mock_config_entry, mock_device)
    await _async_set_room_temperature(hass, 23)
    user_settings = replace(AUTO_SETTINGS, room_temperature_setpoint=23.0)
    mock_device.fetch_settings.return_value = user_settings
    await async_poll(hass, freezer, 2)
    key = storage_key(mock_config_entry)
    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    mock_device.fetch_settings.return_value = replace(
        user_settings,
        system_working_mode=None,
    )
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    coordinator = get_coordinator(mock_config_entry)
    assert not coordinator.restore_attempted
    assert key in hass_storage

    mock_device.fetch_settings.return_value = user_settings
    await async_poll(hass, freezer)

    assert coordinator.restore_attempted
    assert _room_target(hass) == 23
    assert coordinator.data.targets.room_source is TargetSource.USER


async def test_refresh_after_writes_is_debounced(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    init_integration: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test writes request one poll 2 s after the last write, not at once."""
    await _async_set_percentage(hass, 50)
    await _async_set_percentage(hass, 70)
    assert mock_device.fetch_readings.await_count == 1

    await async_poll(hass, freezer, 1)
    assert mock_device.fetch_readings.await_count == 1

    await async_poll(hass, freezer, 1)
    assert mock_device.fetch_readings.await_count == 2

    await async_poll(hass, freezer, 5)
    assert mock_device.fetch_readings.await_count == 2
    assert init_integration.state is ConfigEntryState.LOADED


@pytest.mark.usefixtures("init_integration")
async def test_data_patched_right_after_write(
    hass: HomeAssistant,
    mock_device: MagicMock,
) -> None:
    """Test a verified write is shown before the next poll."""
    await _async_set_percentage(hass, 50)

    mock_device.set_fan_speed.assert_awaited_once_with(50)
    assert mock_device.fetch_readings.await_count == 1
    assert get_state(hass, FAN_SPEED_SETPOINT_ENTITY_ID).state == "50"
    # The effective fan output is a reading, so it changes with the next poll.
    assert get_state(hass, FAN_ENTITY_ID).attributes[ATTR_PERCENTAGE] == 60
