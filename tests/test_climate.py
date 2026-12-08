"""Tests for the climate entity of the Nilan CTS 700 integration."""

from dataclasses import replace
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock, call

import pytest
from aionilan import NilanConnectionError
from aionilan.cts700 import (
    OperationMode,
    PauseOption,
    Settings,
    TargetSource,
    VentilationMode,
)
from homeassistant.components.climate import (
    ATTR_CURRENT_HUMIDITY,
    ATTR_CURRENT_TEMPERATURE,
    ATTR_HVAC_ACTION,
    ATTR_HVAC_MODE,
    ATTR_HVAC_MODES,
    ATTR_MAX_TEMP,
    ATTR_MIN_TEMP,
    ATTR_TARGET_TEMP_STEP,
    SERVICE_SET_HVAC_MODE,
    SERVICE_SET_TEMPERATURE,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_SUPPORTED_FEATURES,
    ATTR_TEMPERATURE,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    Platform,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from . import (
    AUTO_SETTINGS,
    CLIMATE_ENTITY_ID,
    SCHEDULE_RECORD,
    SETTINGS,
    async_poll,
    get_coordinator,
    get_state,
    setup_integration,
)

if TYPE_CHECKING:
    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry


async def _async_call(
    hass: HomeAssistant,
    service: str,
    data: dict[str, Any] | None = None,
) -> None:
    """Call a climate action on the climate entity."""
    await hass.services.async_call(
        Platform.CLIMATE,
        service,
        {ATTR_ENTITY_ID: CLIMATE_ENTITY_ID, **(data or {})},
        blocking=True,
    )


def _calls_since(device: MagicMock, start: int) -> list[Any]:
    """Return the calls made on the device mock after the first `start` calls."""
    return list(device.mock_calls[start:])


@pytest.mark.usefixtures("init_integration")
async def test_state(hass: HomeAssistant) -> None:
    """Test the climate entity shows the polled values (Acc test:252)."""
    state = get_state(hass, CLIMATE_ENTITY_ID)

    assert state.state == HVACMode.HEAT_COOL
    assert state.attributes[ATTR_CURRENT_TEMPERATURE] == 21
    assert state.attributes[ATTR_TEMPERATURE] == 22
    assert state.attributes[ATTR_CURRENT_HUMIDITY] == 48
    assert state.attributes[ATTR_HVAC_ACTION] == HVACAction.HEATING
    assert state.attributes[ATTR_HVAC_MODES] == [
        HVACMode.OFF,
        HVACMode.HEAT,
        HVACMode.COOL,
        HVACMode.HEAT_COOL,
    ]
    assert state.attributes[ATTR_MIN_TEMP] == 5
    assert state.attributes[ATTR_MAX_TEMP] == 50
    assert state.attributes[ATTR_TARGET_TEMP_STEP] == 0.5
    assert state.attributes[ATTR_SUPPORTED_FEATURES] == (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_OFF
        | ClimateEntityFeature.TURN_ON
    )


@pytest.mark.parametrize(
    ("settings", "hvac_mode"),
    [
        (replace(SETTINGS, ventilation_mode=VentilationMode.AUTO), HVACMode.HEAT_COOL),
        (replace(SETTINGS, ventilation_mode=VentilationMode.COOLING), HVACMode.COOL),
        (replace(SETTINGS, ventilation_mode=VentilationMode.HEATING), HVACMode.HEAT),
        (replace(SETTINGS, pause=PauseOption.DHW), HVACMode.HEAT_COOL),
        (replace(SETTINGS, pause=PauseOption.VENTILATION), HVACMode.OFF),
        (replace(SETTINGS, pause=PauseOption.ALL), HVACMode.OFF),
    ],
)
async def test_hvac_mode(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
    settings: Settings,
    hvac_mode: HVACMode,
) -> None:
    """Test the HVAC mode follows the pause and forced mode registers."""
    mock_device.fetch_settings.return_value = settings

    await setup_integration(hass, mock_config_entry)

    assert get_state(hass, CLIMATE_ENTITY_ID).state == hvac_mode


@pytest.mark.parametrize(
    ("settings", "hvac_action"),
    [
        (replace(SETTINGS, operation_mode=OperationMode.COOLING), HVACAction.COOLING),
        (replace(SETTINGS, operation_mode=OperationMode.HEATING), HVACAction.HEATING),
        (replace(SETTINGS, operation_mode=OperationMode.VENTILATION), HVACAction.IDLE),
        (replace(SETTINGS, operation_mode=OperationMode.DHW), HVACAction.IDLE),
        (replace(SETTINGS, operation_mode=OperationMode.UNDEFINED), HVACAction.IDLE),
        (replace(SETTINGS, pause=PauseOption.VENTILATION), HVACAction.OFF),
        (replace(SETTINGS, pause=PauseOption.ALL), HVACAction.OFF),
    ],
)
async def test_hvac_action(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
    settings: Settings,
    hvac_action: HVACAction,
) -> None:
    """Test the HVAC action follows the regulation mode (Acc:422-432)."""
    mock_device.fetch_settings.return_value = settings

    await setup_integration(hass, mock_config_entry)

    state = get_state(hass, CLIMATE_ENTITY_ID)
    assert state.attributes[ATTR_HVAC_ACTION] == hvac_action


@pytest.mark.usefixtures("init_integration")
async def test_set_hvac_mode_heat_unpauses_then_sets_mode(
    hass: HomeAssistant,
    mock_device: MagicMock,
) -> None:
    """Test heat resumes ventilation, then forces heating (Acc test:196)."""
    start = len(mock_device.mock_calls)

    await _async_call(hass, SERVICE_SET_HVAC_MODE, {ATTR_HVAC_MODE: HVACMode.HEAT})

    assert _calls_since(mock_device, start) == [
        call.set_ventilation_paused(False),
        call.set_ventilation_mode(VentilationMode.HEATING),
    ]
    assert get_state(hass, CLIMATE_ENTITY_ID).state == HVACMode.HEAT


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize(
    ("hvac_mode", "writes"),
    [
        (HVACMode.OFF, [call.set_ventilation_paused(True)]),
        (
            HVACMode.COOL,
            [
                call.set_ventilation_paused(False),
                call.set_ventilation_mode(VentilationMode.COOLING),
            ],
        ),
        (
            HVACMode.HEAT_COOL,
            [
                call.set_ventilation_paused(False),
                call.set_ventilation_mode(VentilationMode.AUTO),
            ],
        ),
    ],
)
async def test_set_hvac_mode(
    hass: HomeAssistant,
    mock_device: MagicMock,
    hvac_mode: HVACMode,
    writes: list[Any],
) -> None:
    """Test off only pauses ventilation; the other modes resume it and force it."""
    start = len(mock_device.mock_calls)

    await _async_call(hass, SERVICE_SET_HVAC_MODE, {ATTR_HVAC_MODE: hvac_mode})

    assert _calls_since(mock_device, start) == writes
    assert get_state(hass, CLIMATE_ENTITY_ID).state == hvac_mode


@pytest.mark.usefixtures("init_integration")
async def test_cool_mode_and_action(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_device: MagicMock,
) -> None:
    """Test forced cooling is written and shown with its action (Acc test:317)."""
    mock_device.fetch_settings.return_value = replace(
        SETTINGS,
        operation_mode=OperationMode.COOLING,
        ventilation_mode=VentilationMode.COOLING,
    )

    await _async_call(hass, SERVICE_SET_HVAC_MODE, {ATTR_HVAC_MODE: HVACMode.COOL})
    await async_poll(hass, freezer, 2)

    mock_device.set_ventilation_mode.assert_awaited_once_with(VentilationMode.COOLING)
    state = get_state(hass, CLIMATE_ENTITY_ID)
    assert state.state == HVACMode.COOL
    assert state.attributes[ATTR_HVAC_ACTION] == HVACAction.COOLING


@pytest.mark.parametrize("schedule_option", [True])
async def test_set_temperature_records_override(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test a new target is written, shown at once and kept over the schedule."""
    mock_device.fetch_settings.return_value = AUTO_SETTINGS
    mock_device.fetch_active_week_program.return_value = SCHEDULE_RECORD
    await setup_integration(hass, mock_config_entry)
    assert get_state(hass, CLIMATE_ENTITY_ID).attributes[ATTR_TEMPERATURE] == 20

    await _async_call(hass, SERVICE_SET_TEMPERATURE, {ATTR_TEMPERATURE: 21.5})

    mock_device.set_room_temperature_setpoint.assert_awaited_once_with(21.5)
    assert get_state(hass, CLIMATE_ENTITY_ID).attributes[ATTR_TEMPERATURE] == 21.5
    targets = get_coordinator(mock_config_entry).data.targets
    assert targets.room_source is TargetSource.USER

    mock_device.fetch_settings.return_value = replace(
        AUTO_SETTINGS,
        room_temperature_setpoint=21.5,
    )
    await async_poll(hass, freezer, 2)

    assert get_state(hass, CLIMATE_ENTITY_ID).attributes[ATTR_TEMPERATURE] == 21.5


@pytest.mark.usefixtures("init_integration")
async def test_set_temperature_with_hvac_mode(
    hass: HomeAssistant,
    mock_device: MagicMock,
) -> None:
    """Test a set_temperature action with a mode sets the mode first."""
    start = len(mock_device.mock_calls)

    await _async_call(
        hass,
        SERVICE_SET_TEMPERATURE,
        {ATTR_TEMPERATURE: 23, ATTR_HVAC_MODE: HVACMode.COOL},
    )

    assert _calls_since(mock_device, start) == [
        call.set_ventilation_paused(False),
        call.set_ventilation_mode(VentilationMode.COOLING),
        call.set_room_temperature_setpoint(23.0),
    ]


@pytest.mark.usefixtures("init_integration")
async def test_set_temperature_with_unsupported_hvac_mode(
    hass: HomeAssistant,
    mock_device: MagicMock,
) -> None:
    """Test a set_temperature action with an unsupported mode writes nothing."""
    start = len(mock_device.mock_calls)
    data = {ATTR_TEMPERATURE: 23, ATTR_HVAC_MODE: HVACMode.AUTO}

    with pytest.raises(ServiceValidationError):
        await _async_call(hass, SERVICE_SET_TEMPERATURE, data)

    assert _calls_since(mock_device, start) == []


@pytest.mark.usefixtures("init_integration")
async def test_turn_off_and_on(
    hass: HomeAssistant,
    mock_device: MagicMock,
) -> None:
    """Test off pauses ventilation and on resumes it without writing the mode."""
    start = len(mock_device.mock_calls)

    await _async_call(hass, SERVICE_TURN_OFF)
    assert get_state(hass, CLIMATE_ENTITY_ID).state == HVACMode.OFF
    await _async_call(hass, SERVICE_TURN_ON)

    assert _calls_since(mock_device, start) == [
        call.set_ventilation_paused(True),
        call.set_ventilation_paused(False),
    ]
    assert get_state(hass, CLIMATE_ENTITY_ID).state == HVACMode.HEAT_COOL


@pytest.mark.usefixtures("init_integration")
async def test_mode_write_skipped_when_pause_write_fails(
    hass: HomeAssistant,
    mock_device: MagicMock,
) -> None:
    """Test the mode is not written when resuming ventilation fails (Acc:197-204)."""
    mock_device.set_ventilation_paused.side_effect = NilanConnectionError(
        "Port not open."
    )
    data = {ATTR_HVAC_MODE: HVACMode.HEAT}

    with pytest.raises(HomeAssistantError) as exc_info:
        await _async_call(hass, SERVICE_SET_HVAC_MODE, data)

    assert exc_info.value.translation_key == "command_failed"
    mock_device.set_ventilation_mode.assert_not_called()


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize("temperature", [4.5, 50.5])
async def test_out_of_range_temperature_is_rejected(
    hass: HomeAssistant,
    mock_device: MagicMock,
    temperature: float,
) -> None:
    """Test Home Assistant rejects a target outside 5 to 50 °C before writing."""
    data = {ATTR_TEMPERATURE: temperature}

    with pytest.raises(ServiceValidationError):
        await _async_call(hass, SERVICE_SET_TEMPERATURE, data)

    mock_device.set_room_temperature_setpoint.assert_not_called()
