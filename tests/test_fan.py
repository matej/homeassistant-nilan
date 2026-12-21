"""Tests for the ventilation fan of the Nilan CTS 700 integration."""

import logging
from dataclasses import replace
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock, call

import pytest
from aionilan import NilanConnectionError
from aionilan.cts700 import PauseOption
from homeassistant.components.fan import (
    ATTR_PERCENTAGE,
    ATTR_PERCENTAGE_STEP,
    SERVICE_SET_PERCENTAGE,
    FanEntityFeature,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_SUPPORTED_FEATURES,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    Platform,
)
from homeassistant.exceptions import HomeAssistantError

from . import (
    AUTO_SETTINGS,
    FAN_ENTITY_ID,
    READINGS,
    SCHEDULE_RECORD,
    SETTINGS,
    async_poll,
    get_state,
    log_messages,
    setup_integration,
)

if TYPE_CHECKING:
    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry

FAN_SPEED_SETPOINT_ENTITY_ID = "sensor.nilan_compact_p_fan_speed_setpoint"


async def _async_call(
    hass: HomeAssistant,
    service: str,
    data: dict[str, Any] | None = None,
) -> None:
    """Call a fan action on the ventilation fan."""
    await hass.services.async_call(
        Platform.FAN,
        service,
        {ATTR_ENTITY_ID: FAN_ENTITY_ID, **(data or {})},
        blocking=True,
    )


def _calls_since(device: MagicMock, start: int) -> list[Any]:
    """Return the calls made on the device mock after the first `start` calls."""
    return list(device.mock_calls[start:])


@pytest.mark.usefixtures("init_integration")
async def test_capabilities(hass: HomeAssistant) -> None:
    """Test the fan supports the full effective output range (Acc test:242)."""
    state = get_state(hass, FAN_ENTITY_ID)

    assert state.attributes[ATTR_PERCENTAGE_STEP] == 1
    assert state.attributes[ATTR_SUPPORTED_FEATURES] == (
        FanEntityFeature.SET_SPEED
        | FanEntityFeature.TURN_ON
        | FanEntityFeature.TURN_OFF
    )


@pytest.mark.usefixtures("init_integration")
async def test_state(hass: HomeAssistant) -> None:
    """Test the fan shows the effective inlet fan output (Acc test:252)."""
    state = get_state(hass, FAN_ENTITY_ID)

    assert state.state == STATE_ON
    assert state.attributes[ATTR_PERCENTAGE] == 60


@pytest.mark.usefixtures("init_integration")
async def test_turn_off_pauses_ventilation(
    hass: HomeAssistant,
    mock_device: MagicMock,
) -> None:
    """Test turning the fan off pauses ventilation only (Acc test:196)."""
    await _async_call(hass, SERVICE_TURN_OFF)

    mock_device.set_ventilation_paused.assert_awaited_once_with(True)
    mock_device.set_fan_speed.assert_not_called()
    state = get_state(hass, FAN_ENTITY_ID)
    assert state.state == STATE_OFF
    assert state.attributes[ATTR_PERCENTAGE] == 0


@pytest.mark.parametrize("pause", [PauseOption.VENTILATION, PauseOption.ALL])
async def test_paused_is_off_with_zero_percentage(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
    pause: PauseOption,
) -> None:
    """Test a ventilation pause shows the fan off at 0 % (Acc test:404)."""
    mock_device.fetch_settings.return_value = replace(SETTINGS, pause=pause)

    await setup_integration(hass, mock_config_entry)

    state = get_state(hass, FAN_ENTITY_ID)
    assert state.state == STATE_OFF
    assert state.attributes[ATTR_PERCENTAGE] == 0


async def test_speed_is_unknown_until_the_fan_restarts(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test a resumed fan that still stands is on without a speed.

    HomeKit Bridge turns "on at 0 %" into 1 %, which Apple Home could write back.
    """
    mock_device.fetch_readings.return_value = replace(READINGS, inlet_fan_output=0)
    await setup_integration(hass, mock_config_entry)

    state = get_state(hass, FAN_ENTITY_ID)
    assert state.state == STATE_ON
    assert state.attributes[ATTR_PERCENTAGE] is None

    mock_device.fetch_readings.return_value = replace(READINGS, inlet_fan_output=30)
    await async_poll(hass, freezer)

    assert get_state(hass, FAN_ENTITY_ID).attributes[ATTR_PERCENTAGE] == 30


@pytest.mark.usefixtures("init_integration")
async def test_set_percentage_zero_pauses_and_low_values_clamp(
    hass: HomeAssistant,
    mock_device: MagicMock,
) -> None:
    """Test 0 % pauses and low speeds rise to the 20 % minimum (Acc test:418)."""
    await _async_call(hass, SERVICE_SET_PERCENTAGE, {ATTR_PERCENTAGE: 0})

    mock_device.set_ventilation_paused.assert_awaited_once_with(True)
    mock_device.set_fan_speed.assert_not_called()

    # The fan is paused now, so it is resumed before the speed is written.
    start = len(mock_device.mock_calls)
    await _async_call(hass, SERVICE_SET_PERCENTAGE, {ATTR_PERCENTAGE: 10})

    assert _calls_since(mock_device, start) == [
        call.set_ventilation_paused(False),
        call.set_fan_speed(20),
    ]


@pytest.mark.usefixtures("init_integration")
async def test_turn_on_then_set_percentage(
    hass: HomeAssistant,
    mock_device: MagicMock,
) -> None:
    """Test the separate actions HomeKit sends to start the fan (Acc test:428)."""
    start = len(mock_device.mock_calls)

    await _async_call(hass, SERVICE_TURN_ON)
    await _async_call(hass, SERVICE_SET_PERCENTAGE, {ATTR_PERCENTAGE: 50})

    assert _calls_since(mock_device, start) == [
        call.set_ventilation_paused(False),
        call.set_fan_speed(50),
    ]


@pytest.mark.parametrize("pause", [PauseOption.VENTILATION, PauseOption.ALL])
async def test_set_percentage_unpauses_when_paused(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
    pause: PauseOption,
) -> None:
    """Test a speed for a paused fan resumes ventilation first.

    HomeKit Bridge only changes the speed when it starts a stopped fan, so
    without this the fan could not be started from the Home app.
    """
    mock_device.fetch_settings.return_value = replace(SETTINGS, pause=pause)
    await setup_integration(hass, mock_config_entry)
    start = len(mock_device.mock_calls)

    await _async_call(hass, SERVICE_SET_PERCENTAGE, {ATTR_PERCENTAGE: 50})

    assert _calls_since(mock_device, start) == [
        call.set_ventilation_paused(False),
        call.set_fan_speed(50),
    ]


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize(
    ("percentage", "writes"),
    [
        (None, [call.set_ventilation_paused(False)]),
        (30, [call.set_ventilation_paused(False), call.set_fan_speed(30)]),
        (10, [call.set_ventilation_paused(False), call.set_fan_speed(20)]),
        (0, [call.set_ventilation_paused(True)]),
    ],
)
async def test_turn_on(
    hass: HomeAssistant,
    mock_device: MagicMock,
    percentage: int | None,
    writes: list[Any],
) -> None:
    """Test turning on resumes ventilation and applies a requested speed."""
    data = {} if percentage is None else {ATTR_PERCENTAGE: percentage}
    start = len(mock_device.mock_calls)

    await _async_call(hass, SERVICE_TURN_ON, data)

    assert _calls_since(mock_device, start) == writes


@pytest.mark.parametrize("schedule_option", [True])
async def test_reports_output_and_never_retries(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test a speed is written once and the output is reported (Acc test:369)."""
    mock_device.fetch_readings.return_value = replace(READINGS, inlet_fan_output=40)
    mock_device.fetch_settings.return_value = AUTO_SETTINGS
    mock_device.fetch_active_week_program.return_value = SCHEDULE_RECORD
    await setup_integration(hass, mock_config_entry)

    await _async_call(hass, SERVICE_SET_PERCENTAGE, {ATTR_PERCENTAGE: 60})
    mock_device.fetch_readings.return_value = replace(READINGS, inlet_fan_output=63)
    await async_poll(hass, freezer, 2)
    await async_poll(hass, freezer)

    mock_device.set_fan_speed.assert_awaited_once_with(60)
    assert get_state(hass, FAN_ENTITY_ID).attributes[ATTR_PERCENTAGE] == 63


async def test_falls_back_to_user_target_and_warns_once(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test the user target is shown while the output is missing (Acc test:586)."""
    mock_device.fetch_readings.return_value = replace(READINGS, inlet_fan_output=None)
    mock_device.fetch_settings.return_value = replace(SETTINGS, fan_speed=45)
    await setup_integration(hass, mock_config_entry)
    await async_poll(hass, freezer)

    assert get_state(hass, FAN_ENTITY_ID).attributes[ATTR_PERCENTAGE] == 45
    assert log_messages(caplog, logging.WARNING) == [
        "Inlet fan output is unavailable; reporting the user fan-speed target instead."
    ]

    mock_device.fetch_readings.return_value = replace(READINGS, inlet_fan_output=52)
    await async_poll(hass, freezer)

    assert get_state(hass, FAN_ENTITY_ID).attributes[ATTR_PERCENTAGE] == 52
    infos = log_messages(caplog, logging.INFO)
    assert "Inlet fan output is available again." in infos
    assert len(log_messages(caplog, logging.WARNING)) == 1


@pytest.mark.usefixtures("init_integration")
async def test_write_failure_raises_homeassistant_error_with_reason(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_device: MagicMock,
) -> None:
    """Test a failed write reports the readable reason (Acc test:646)."""
    mock_device.set_fan_speed.side_effect = NilanConnectionError("Port Not Open")
    data = {ATTR_PERCENTAGE: 50}

    with pytest.raises(HomeAssistantError) as exc_info:
        await _async_call(hass, SERVICE_SET_PERCENTAGE, data)

    assert exc_info.value.translation_domain == "nilan_cts700"
    assert exc_info.value.translation_key == "command_failed"
    assert exc_info.value.translation_placeholders == {"error": "Port Not Open"}
    # A failed write changes nothing and requests no refresh.
    assert get_state(hass, FAN_SPEED_SETPOINT_ENTITY_ID).state == "60"
    await async_poll(hass, freezer, 2)
    assert mock_device.fetch_readings.await_count == 1
