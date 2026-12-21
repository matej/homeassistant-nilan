"""Tests for the hot water heater of the Nilan CTS 700 integration."""

from dataclasses import replace
from typing import TYPE_CHECKING, Any

import pytest
from aionilan import NilanValueError
from aionilan.cts700 import PauseOption, TargetSource
from homeassistant.components.water_heater import (
    ATTR_CURRENT_TEMPERATURE,
    ATTR_MAX_TEMP,
    ATTR_MIN_TEMP,
    ATTR_OPERATION_LIST,
    ATTR_OPERATION_MODE,
    ATTR_TARGET_TEMP_STEP,
    SERVICE_SET_OPERATION_MODE,
    SERVICE_SET_TEMPERATURE,
    STATE_HEAT_PUMP,
    WaterHeaterEntityFeature,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_SUPPORTED_FEATURES,
    ATTR_TEMPERATURE,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    Platform,
)
from homeassistant.exceptions import ServiceValidationError

from . import (
    SETTINGS,
    WATER_HEATER_ENTITY_ID,
    get_coordinator,
    get_state,
    setup_integration,
)

if TYPE_CHECKING:
    from unittest.mock import MagicMock

    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry


async def _async_call(
    hass: HomeAssistant,
    service: str,
    data: dict[str, Any] | None = None,
) -> None:
    """Call a water heater action on the hot water heater."""
    await hass.services.async_call(
        Platform.WATER_HEATER,
        service,
        {ATTR_ENTITY_ID: WATER_HEATER_ENTITY_ID, **(data or {})},
        blocking=True,
    )


@pytest.mark.usefixtures("init_integration")
async def test_capabilities(hass: HomeAssistant) -> None:
    """Test the controller's hot water range and modes (Acc test:211)."""
    state = get_state(hass, WATER_HEATER_ENTITY_ID)

    assert state.attributes[ATTR_MIN_TEMP] == 10
    assert state.attributes[ATTR_MAX_TEMP] == 65
    assert state.attributes[ATTR_TARGET_TEMP_STEP] == 1
    features = WaterHeaterEntityFeature(state.attributes[ATTR_SUPPORTED_FEATURES])
    assert features == (
        WaterHeaterEntityFeature.TARGET_TEMPERATURE
        | WaterHeaterEntityFeature.OPERATION_MODE
        | WaterHeaterEntityFeature.ON_OFF
    )
    # Cooling and automatic modes do not exist for hot water (Acc test:232).
    assert state.attributes[ATTR_OPERATION_LIST] == [STATE_HEAT_PUMP, STATE_OFF]


@pytest.mark.usefixtures("init_integration")
async def test_state(hass: HomeAssistant) -> None:
    """Test the hot water heater shows the polled values (Acc test:252)."""
    state = get_state(hass, WATER_HEATER_ENTITY_ID)

    assert state.state == STATE_HEAT_PUMP
    assert state.attributes[ATTR_CURRENT_TEMPERATURE] == 51
    assert state.attributes[ATTR_TEMPERATURE] == 50
    assert state.attributes[ATTR_OPERATION_MODE] == STATE_HEAT_PUMP


@pytest.mark.parametrize(
    ("pause", "expected"),
    [
        (PauseOption.DISABLED, STATE_HEAT_PUMP),
        (PauseOption.VENTILATION, STATE_HEAT_PUMP),
        (PauseOption.DHW, STATE_OFF),
        (PauseOption.ALL, STATE_OFF),
    ],
)
async def test_state_follows_hot_water_pause(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
    pause: PauseOption,
    expected: str,
) -> None:
    """Test the heater is off only while hot water production is paused."""
    mock_device.fetch_settings.return_value = replace(SETTINGS, pause=pause)

    await setup_integration(hass, mock_config_entry)

    assert get_state(hass, WATER_HEATER_ENTITY_ID).state == expected


@pytest.mark.usefixtures("init_integration")
async def test_turn_off_pauses_dhw(
    hass: HomeAssistant,
    mock_device: MagicMock,
) -> None:
    """Test turning off pauses hot water production only (Acc test:196)."""
    await _async_call(hass, SERVICE_TURN_OFF)

    mock_device.set_dhw_paused.assert_awaited_once_with(True)
    mock_device.set_ventilation_paused.assert_not_called()
    assert get_state(hass, WATER_HEATER_ENTITY_ID).state == STATE_OFF


async def test_turn_on_resumes_dhw(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test turning on resumes hot water production."""
    mock_device.fetch_settings.return_value = replace(SETTINGS, pause=PauseOption.DHW)
    await setup_integration(hass, mock_config_entry)
    assert get_state(hass, WATER_HEATER_ENTITY_ID).state == STATE_OFF

    await _async_call(hass, SERVICE_TURN_ON)

    mock_device.set_dhw_paused.assert_awaited_once_with(False)
    assert get_state(hass, WATER_HEATER_ENTITY_ID).state == STATE_HEAT_PUMP


async def test_set_temperature(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test a new hot water target is written and shown at once."""
    await _async_call(hass, SERVICE_SET_TEMPERATURE, {ATTR_TEMPERATURE: 55})

    mock_device.set_dhw_temperature_setpoint.assert_awaited_once_with(55.0)
    assert get_state(hass, WATER_HEATER_ENTITY_ID).attributes[ATTR_TEMPERATURE] == 55
    targets = get_coordinator(init_integration).data.targets
    assert targets.dhw_source is TargetSource.USER


@pytest.mark.usefixtures("init_integration")
async def test_set_temperature_rejected_by_controller_range(
    hass: HomeAssistant,
    mock_device: MagicMock,
) -> None:
    """Test a target the library refuses becomes a validation error."""
    mock_device.set_dhw_temperature_setpoint.side_effect = NilanValueError(
        "Value outside of acceptable range."
    )
    data = {ATTR_TEMPERATURE: 70}

    with pytest.raises(ServiceValidationError) as exc_info:
        await _async_call(hass, SERVICE_SET_TEMPERATURE, data)

    assert exc_info.value.translation_key == "value_out_of_range"
    assert get_state(hass, WATER_HEATER_ENTITY_ID).attributes[ATTR_TEMPERATURE] == 50


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize(
    ("service", "extra"),
    [
        (SERVICE_SET_OPERATION_MODE, {}),
        (SERVICE_SET_TEMPERATURE, {ATTR_TEMPERATURE: 55}),
    ],
)
async def test_unknown_operation_mode_is_refused(
    hass: HomeAssistant,
    mock_device: MagicMock,
    service: str,
    extra: dict[str, Any],
) -> None:
    """Test other operation modes are refused without a write (Acc test:232)."""
    with pytest.raises(ServiceValidationError):
        await _async_call(hass, service, {ATTR_OPERATION_MODE: "eco", **extra})

    mock_device.set_dhw_paused.assert_not_called()
    mock_device.set_dhw_temperature_setpoint.assert_not_called()


@pytest.mark.parametrize(
    ("pause", "mode", "paused"),
    [
        (PauseOption.DISABLED, STATE_OFF, True),
        (PauseOption.DHW, STATE_HEAT_PUMP, False),
    ],
)
async def test_set_operation_mode(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
    pause: PauseOption,
    mode: str,
    paused: bool,
) -> None:
    """Test the modes pause and resume hot water production only."""
    mock_device.fetch_settings.return_value = replace(SETTINGS, pause=pause)
    await setup_integration(hass, mock_config_entry)

    await _async_call(hass, SERVICE_SET_OPERATION_MODE, {ATTR_OPERATION_MODE: mode})

    mock_device.set_dhw_paused.assert_awaited_once_with(paused)
    mock_device.set_ventilation_paused.assert_not_called()
    assert get_state(hass, WATER_HEATER_ENTITY_ID).state == mode


@pytest.mark.usefixtures("init_integration")
async def test_set_temperature_with_operation_mode(
    hass: HomeAssistant,
    mock_device: MagicMock,
) -> None:
    """Test a mode given with a temperature is applied too."""
    data = {ATTR_TEMPERATURE: 55, ATTR_OPERATION_MODE: STATE_OFF}

    await _async_call(hass, SERVICE_SET_TEMPERATURE, data)

    mock_device.set_dhw_paused.assert_awaited_once_with(True)
    mock_device.set_dhw_temperature_setpoint.assert_awaited_once_with(55.0)
