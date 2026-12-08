"""Tests for the sensors of the Nilan CTS 700 integration."""

import logging
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest
from aionilan.cts700 import OperationMode, SystemWorkingMode
from homeassistant.components.climate import ATTR_CURRENT_TEMPERATURE
from homeassistant.components.sensor import (
    ATTR_OPTIONS,
    ATTR_STATE_CLASS,
    SensorDeviceClass,
    SensorStateClass,
)
from homeassistant.const import (
    ATTR_DEVICE_CLASS,
    ATTR_UNIT_OF_MEASUREMENT,
    PERCENTAGE,
    STATE_UNKNOWN,
    EntityCategory,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.helpers.entity_registry import EntityRegistry, RegistryEntryDisabler

from . import (
    AUTO_SETTINGS,
    CLIMATE_ENTITY_ID,
    MAC,
    READINGS,
    SCHEDULE_RECORD,
    SETTINGS,
    async_poll,
    get_state,
    log_messages,
    setup_integration,
)

if TYPE_CHECKING:
    from unittest.mock import MagicMock

    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry

# Object ID: (unique ID key, entity category, enabled by default).
SENSORS: dict[str, tuple[str, EntityCategory | None, bool]] = {
    "room_temperature": ("room_temperature", None, True),
    "outdoor_temperature": ("outdoor_temperature", None, True),
    "panel_temperature": ("panel_temperature", None, True),
    "hot_water_temperature": ("hot_water_temperature", None, True),
    "humidity": ("humidity", None, True),
    "operation_mode": ("operation_mode", None, True),
    "working_mode": ("system_working_mode", EntityCategory.DIAGNOSTIC, True),
    "fan_speed_setpoint": ("fan_speed_setpoint", EntityCategory.DIAGNOSTIC, True),
    "inlet_fan_output": ("inlet_fan_output", EntityCategory.DIAGNOSTIC, False),
    "inlet_filter_life": ("inlet_filter_life", EntityCategory.DIAGNOSTIC, True),
    "outlet_filter_life": ("outlet_filter_life", EntityCategory.DIAGNOSTIC, True),
    "inlet_filter_days_remaining": (
        "inlet_filter_days_remaining",
        EntityCategory.DIAGNOSTIC,
        True,
    ),
    "outlet_filter_days_remaining": (
        "outlet_filter_days_remaining",
        EntityCategory.DIAGNOSTIC,
        True,
    ),
    "room_target_source": ("room_target_source", EntityCategory.DIAGNOSTIC, False),
    "hot_water_target_source": (
        "hot_water_target_source",
        EntityCategory.DIAGNOSTIC,
        False,
    ),
}
# Object ID: state with the values of the plugin harness (Acc test:252-272).
STATES = {
    "room_temperature": "21.0",
    "outdoor_temperature": "-5.0",
    "panel_temperature": "20.0",
    "hot_water_temperature": "51.0",
    "humidity": "48",
    "operation_mode": "heating",
    "working_mode": "manual",
    "fan_speed_setpoint": "60",
    "inlet_fan_output": "60",
    "inlet_filter_life": "34",
    "outlet_filter_life": "0",
    "inlet_filter_days_remaining": "31",
    "outlet_filter_days_remaining": "0",
    "room_target_source": "user",
    "hot_water_target_source": "user",
}
DEVICE_CLASSES = {
    "room_temperature": SensorDeviceClass.TEMPERATURE,
    "outdoor_temperature": SensorDeviceClass.TEMPERATURE,
    "panel_temperature": SensorDeviceClass.TEMPERATURE,
    "hot_water_temperature": SensorDeviceClass.TEMPERATURE,
    "humidity": SensorDeviceClass.HUMIDITY,
    "operation_mode": SensorDeviceClass.ENUM,
    "working_mode": SensorDeviceClass.ENUM,
    "inlet_filter_days_remaining": SensorDeviceClass.DURATION,
    "outlet_filter_days_remaining": SensorDeviceClass.DURATION,
    "room_target_source": SensorDeviceClass.ENUM,
    "hot_water_target_source": SensorDeviceClass.ENUM,
}
UNITS = {
    "room_temperature": UnitOfTemperature.CELSIUS,
    "outdoor_temperature": UnitOfTemperature.CELSIUS,
    "panel_temperature": UnitOfTemperature.CELSIUS,
    "hot_water_temperature": UnitOfTemperature.CELSIUS,
    "humidity": PERCENTAGE,
    "fan_speed_setpoint": PERCENTAGE,
    "inlet_fan_output": PERCENTAGE,
    "inlet_filter_life": PERCENTAGE,
    "outlet_filter_life": PERCENTAGE,
    "inlet_filter_days_remaining": UnitOfTime.DAYS,
    "outlet_filter_days_remaining": UnitOfTime.DAYS,
}
FILTER_SENSORS = (
    "inlet_filter_life",
    "outlet_filter_life",
    "inlet_filter_days_remaining",
    "outlet_filter_days_remaining",
)


def _entity_id(object_id: str) -> str:
    """Return the entity ID of a sensor of the controller."""
    return f"sensor.nilan_compact_p_{object_id}"


def _state(hass: HomeAssistant, object_id: str) -> str:
    """Return the state of a sensor of the controller."""
    return get_state(hass, _entity_id(object_id)).state


@pytest.mark.usefixtures("init_integration")
async def test_entity_registry(entity_registry: EntityRegistry) -> None:
    """Test unique IDs, categories, translation keys and disabled sensors."""
    for object_id, (key, category, enabled) in SENSORS.items():
        entry = entity_registry.async_get(_entity_id(object_id))
        assert entry is not None, object_id
        assert entry.unique_id == f"{MAC}_{key}"
        assert entry.entity_category == category
        assert entry.translation_key == (None if key == "humidity" else key)
        disabled_by = None if enabled else RegistryEntryDisabler.INTEGRATION
        assert entry.disabled_by == disabled_by, object_id


@pytest.mark.usefixtures("entity_registry_enabled_by_default", "init_integration")
async def test_states(hass: HomeAssistant) -> None:
    """Test the sensors show the polled values (Acc test:252)."""
    for object_id, expected in STATES.items():
        state = get_state(hass, _entity_id(object_id))
        assert state.state == expected, object_id
        assert state.attributes.get(ATTR_DEVICE_CLASS) == DEVICE_CLASSES.get(object_id)
        assert state.attributes.get(ATTR_UNIT_OF_MEASUREMENT) == UNITS.get(object_id)
        # The numeric sensors are measurements; the enum sensors have no state class.
        measured = object_id in UNITS
        state_class = SensorStateClass.MEASUREMENT if measured else None
        assert state.attributes.get(ATTR_STATE_CLASS) == state_class

    operation_mode = get_state(hass, _entity_id("operation_mode"))
    assert operation_mode.attributes[ATTR_OPTIONS] == [
        "undefined",
        "cooling",
        "heating",
        "ventilation",
        "hot_water",
    ]
    working_mode = get_state(hass, _entity_id("working_mode"))
    assert working_mode.attributes[ATTR_OPTIONS] == [
        "idle",
        "auto",
        "extended_operate",
        "manual",
        "lon",
        "service",
    ]
    room_target_source = get_state(hass, _entity_id("room_target_source"))
    assert room_target_source.attributes[ATTR_OPTIONS] == ["schedule", "user"]


async def test_filter_life_clamps(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test filter life at a reset and when overdue (Acc test:509)."""
    mock_device.fetch_readings.return_value = replace(
        READINGS,
        inlet_filter_elapsed_days=0,
        outlet_filter_elapsed_days=100,
    )

    await setup_integration(hass, mock_config_entry)

    assert _state(hass, "inlet_filter_life") == "100"
    assert _state(hass, "inlet_filter_days_remaining") == "90"
    assert _state(hass, "outlet_filter_life") == "0"
    assert _state(hass, "outlet_filter_days_remaining") == "0"


async def test_filter_sensors_unknown_others_update(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test missing filter counters leave the other values updating (Acc test:529)."""
    mock_device.fetch_readings.return_value = replace(
        READINGS,
        inlet_filter_replacement_interval=None,
        outlet_filter_elapsed_days=None,
        room_temperature=23.0,
    )
    await setup_integration(hass, mock_config_entry)
    await async_poll(hass, freezer)

    assert _state(hass, "room_temperature") == "23.0"
    climate = get_state(hass, CLIMATE_ENTITY_ID)
    assert climate.attributes[ATTR_CURRENT_TEMPERATURE] == 23
    for object_id in FILTER_SENSORS:
        assert _state(hass, object_id) == STATE_UNKNOWN, object_id
    assert log_messages(caplog, logging.WARNING) == [
        "Filter counters are unavailable or outside the supported time-based range."
    ]

    mock_device.fetch_readings.return_value = READINGS
    await async_poll(hass, freezer)

    assert _state(hass, "inlet_filter_life") == "34"
    infos = log_messages(caplog, logging.INFO)
    assert "Filter counters returned to the supported time-based range." in infos


@pytest.mark.parametrize(
    ("operation_mode", "expected"),
    [
        (OperationMode.UNDEFINED, "undefined"),
        (OperationMode.COOLING, "cooling"),
        (OperationMode.HEATING, "heating"),
        (OperationMode.VENTILATION, "ventilation"),
        (OperationMode.DHW, "hot_water"),
    ],
)
async def test_operation_mode(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
    operation_mode: OperationMode,
    expected: str,
) -> None:
    """Test every regulation mode maps to an enum state."""
    mock_device.fetch_settings.return_value = replace(
        SETTINGS,
        operation_mode=operation_mode,
    )

    await setup_integration(hass, mock_config_entry)

    assert _state(hass, "operation_mode") == expected


@pytest.mark.parametrize(
    ("working_mode", "expected"),
    [
        (SystemWorkingMode.IDLE, "idle"),
        (SystemWorkingMode.AUTO, "auto"),
        (SystemWorkingMode.EXTENDED_OPERATE, "extended_operate"),
        (SystemWorkingMode.MANUAL, "manual"),
        (SystemWorkingMode.LON, "lon"),
        (SystemWorkingMode.SERVICE, "service"),
        (None, STATE_UNKNOWN),
    ],
)
async def test_working_mode(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
    working_mode: SystemWorkingMode | None,
    expected: str,
) -> None:
    """Test every system working mode maps to an enum state, or unknown."""
    mock_device.fetch_settings.return_value = replace(
        SETTINGS,
        system_working_mode=working_mode,
    )

    await setup_integration(hass, mock_config_entry)

    assert _state(hass, "working_mode") == expected


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_missing_fan_output_is_unknown(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test a missing inlet fan output is unknown, not a fallback value."""
    mock_device.fetch_readings.return_value = replace(READINGS, inlet_fan_output=None)

    await setup_integration(hass, mock_config_entry)

    assert _state(hass, "inlet_fan_output") == STATE_UNKNOWN
    assert _state(hass, "fan_speed_setpoint") == "60"


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
@pytest.mark.parametrize("schedule_option", [True])
async def test_target_sources_follow_schedule(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test the target source sensors show the schedule while it applies."""
    mock_device.fetch_settings.return_value = AUTO_SETTINGS
    mock_device.fetch_active_week_program.return_value = SCHEDULE_RECORD

    await setup_integration(hass, mock_config_entry)

    assert _state(hass, "room_target_source") == "schedule"
    assert _state(hass, "hot_water_target_source") == "schedule"
