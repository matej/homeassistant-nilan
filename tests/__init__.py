"""Tests for the Nilan CTS 700 integration.

The values are the defaults of the Homebridge plugin's test harness
(test/compactPAccessory.test.ts:109-143), so the expectations match its suite.
"""

from dataclasses import replace
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from aionilan.cts700 import (
    ControllerDateTime,
    Metadata,
    OperationMode,
    PauseOption,
    Readings,
    Settings,
    SystemWorkingMode,
    VentilationMode,
    WeekScheduleRecord,
)
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
    get_schema_suggested_value,
)

if TYPE_CHECKING:
    import pytest
    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.config_entries import ConfigFlowResult
    from homeassistant.core import HomeAssistant, State

    from custom_components.nilan_cts700.coordinator import NilanCoordinator

LOGGER_NAME = "custom_components.nilan_cts700"
MAC = "00:11:22:33:44:55"
HOST = "192.0.2.1"
OTHER_HOST = "192.0.2.2"
TITLE = "Nilan Compact P"

CLIMATE_ENTITY_ID = "climate.nilan_compact_p"
FAN_ENTITY_ID = "fan.nilan_compact_p_ventilation"
WATER_HEATER_ENTITY_ID = "water_heater.nilan_compact_p_hot_water"
INLET_BUTTON_ENTITY_ID = "button.nilan_compact_p_reset_inlet_filter"
OUTLET_BUTTON_ENTITY_ID = "button.nilan_compact_p_reset_outlet_filter"

METADATA = Metadata(mac_address=MAC, software_version="1.2.3")
CONTROLLER_TIME = ControllerDateTime(
    second=1,
    minute=2,
    hour=3,
    day=4,
    week_day=5,
    month=6,
    year=26,
)
READINGS = Readings(
    room_temperature=21.0,
    outdoor_temperature=-5.0,
    panel_temperature=20.0,
    humidity=48,
    inlet_fan_output=60,
    inlet_filter_replacement_interval=90,
    inlet_filter_elapsed_days=59,
    outlet_filter_replacement_interval=90,
    outlet_filter_elapsed_days=90,
    dhw_tank_top_temperature=51.0,
    controller_time=CONTROLLER_TIME,
)
SETTINGS = Settings(
    system_working_mode=SystemWorkingMode.MANUAL,
    pause=PauseOption.DISABLED,
    fan_speed=60,
    room_temperature_setpoint=22.0,
    dhw_temperature_setpoint=50.0,
    ventilation_mode=VentilationMode.AUTO,
    operation_mode=OperationMode.HEATING,
)
# Settings of a controller that follows its week program.
AUTO_SETTINGS = replace(SETTINGS, system_working_mode=SystemWorkingMode.AUTO)
# Active week program record of the plugin harness (Acc test:285-293).
SCHEDULE_RECORD = WeekScheduleRecord(
    week_day=5,
    hour=3,
    minute=0,
    temperature=20.0,
    dhw_temperature=48.0,
    flags=0,
    fan_speed=40,
)


def storage_key(entry: MockConfigEntry) -> str:
    """Return the key of the Store that holds the override snapshot of an entry."""
    return f"nilan_cts700.{entry.entry_id}"


def controller_time(**changes: int) -> ControllerDateTime:
    """Return the controller time of the harness with some fields changed."""
    return replace(CONTROLLER_TIME, **changes)


def get_coordinator(entry: MockConfigEntry) -> NilanCoordinator:
    """Return the coordinator of a loaded config entry."""
    coordinator: NilanCoordinator = entry.runtime_data
    return coordinator


def get_state(hass: HomeAssistant, entity_id: str) -> State:
    """Return the state of an entity that must exist."""
    state = hass.states.get(entity_id)
    assert state is not None
    return state


def log_messages(caplog: pytest.LogCaptureFixture, level: int) -> list[str]:
    """Return the messages that the integration logged at a level."""
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == LOGGER_NAME and record.levelno == level
    ]


def suggested_value(result: ConfigFlowResult, key: str) -> Any:
    """Return the value a config or options flow form suggests for a field."""
    schema = result["data_schema"]
    assert schema is not None
    return get_schema_suggested_value(schema.schema, key)


async def setup_integration(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Add a config entry to Home Assistant and set it up."""
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def async_poll(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    seconds: float = 10,
) -> None:
    """Advance the frozen clock and wait for the polls that became due.

    The default of 10 s reaches the next scheduled poll; 2 s reaches the refresh
    that a write requests.
    """
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
