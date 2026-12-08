"""Tests for the diagnostics of the Nilan CTS 700 integration."""

import json
from dataclasses import replace
from typing import TYPE_CHECKING, Any

import aionilan
import pytest
from aionilan import NilanConnectionError
from homeassistant.components.diagnostics import REDACTED
from homeassistant.const import CONF_HOST
from pytest_homeassistant.components.diagnostics import get_diagnostics_for_config_entry

from custom_components.nilan_cts700.const import CONF_SCHEDULE

from . import (
    AUTO_SETTINGS,
    HOST,
    MAC,
    READINGS,
    SCHEDULE_RECORD,
    async_poll,
    setup_integration,
    storage_key,
)

if TYPE_CHECKING:
    from unittest.mock import MagicMock

    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry
    from pytest_homeassistant.typing import ClientSessionGenerator

CONTROLLER_TIME_DICT = {
    "second": 1,
    "minute": 2,
    "hour": 3,
    "day": 4,
    "week_day": 5,
    "month": 6,
    "year": 26,
}
SCHEDULE_RECORD_DICT = {
    "week_day": 5,
    "hour": 3,
    "minute": 0,
    "temperature": 20.0,
    "dhw_temperature": 48.0,
    "flags": 0,
    "fan_speed": 40,
}
READINGS_DICT = {
    "room_temperature": 21.0,
    "outdoor_temperature": -5.0,
    "panel_temperature": 20.0,
    "humidity": 48,
    "inlet_fan_output": 60,
    "inlet_filter_replacement_interval": 90,
    "inlet_filter_elapsed_days": 59,
    "outlet_filter_replacement_interval": 90,
    "outlet_filter_elapsed_days": 90,
    "dhw_tank_top_temperature": 51.0,
    "controller_time": CONTROLLER_TIME_DICT,
}


async def test_diagnostics(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test the diagnostics redact the address and the MAC address."""
    await setup_integration(hass, mock_config_entry)

    diagnostics = await get_diagnostics_for_config_entry(
        hass,
        hass_client,
        mock_config_entry,
    )

    assert diagnostics == {
        "entry": {
            "title": REDACTED,
            "unique_id": REDACTED,
            "data": {CONF_HOST: REDACTED},
            "options": {CONF_SCHEDULE: False},
            "version": 1,
            "minor_version": 1,
        },
        "library_version": aionilan.__version__,
        "metadata": {"mac_address": REDACTED, "software_version": "1.2.3"},
        "coordinator": {
            "last_update_success": True,
            "last_exception": None,
            "connected": True,
            "active_warnings": [],
            "restore_attempted": True,
            "schedule_enabled": False,
        },
        "data": {
            "readings": READINGS_DICT,
            "settings": {
                "system_working_mode": 3,
                "pause": 0,
                "fan_speed": 60,
                "room_temperature_setpoint": 22.0,
                "dhw_temperature_setpoint": 50.0,
                "ventilation_mode": 0,
                "operation_mode": 2,
            },
            "targets": {
                "room_temperature": 22.0,
                "dhw_temperature": 50.0,
                "room_source": "user",
                "dhw_source": "user",
            },
            "schedule": None,
        },
        "resolver_snapshot": None,
    }
    serialized = json.dumps(diagnostics)
    assert HOST not in serialized
    assert MAC not in serialized


async def test_diagnostics_hide_poll_error_messages(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    freezer: FrozenDateTimeFactory,
    init_integration: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test a failed poll reports only the error type, which carries no address."""
    mock_device.fetch_readings.side_effect = NilanConnectionError(
        f"[Errno 111] Connect call failed ('{HOST}', 502)",
    )
    await async_poll(hass, freezer)

    diagnostics = await get_diagnostics_for_config_entry(
        hass,
        hass_client,
        init_integration,
    )

    assert diagnostics["coordinator"]["last_update_success"] is False
    assert diagnostics["coordinator"]["last_exception"] == "NilanConnectionError"
    assert HOST not in json.dumps(diagnostics)


@pytest.mark.parametrize("schedule_option", [True])
async def test_diagnostics_with_restored_override(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    hass_storage: dict[str, Any],
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test the diagnostics show the schedule, warnings and override snapshot."""
    snapshot = {
        "version": 1,
        "saved_at": {**CONTROLLER_TIME_DICT, "minute": 0},
        "schedule": SCHEDULE_RECORD_DICT,
        "user_targets": {"room_temperature": 23.0, "dhw_temperature": 50.0},
        "user_overrides": {"room_temperature": True, "dhw_temperature": False},
    }
    key = storage_key(mock_config_entry)
    hass_storage[key] = {"version": 1, "minor_version": 1, "key": key, "data": snapshot}
    mock_device.fetch_readings.return_value = replace(READINGS, inlet_fan_output=None)
    mock_device.fetch_settings.return_value = replace(
        AUTO_SETTINGS,
        room_temperature_setpoint=23.0,
    )
    mock_device.fetch_active_week_program.return_value = SCHEDULE_RECORD
    await setup_integration(hass, mock_config_entry)

    diagnostics = await get_diagnostics_for_config_entry(
        hass,
        hass_client,
        mock_config_entry,
    )

    assert diagnostics["coordinator"] == {
        "last_update_success": True,
        "last_exception": None,
        "connected": True,
        "active_warnings": ["fan-output"],
        "restore_attempted": True,
        "schedule_enabled": True,
    }
    assert diagnostics["data"] == {
        "readings": {**READINGS_DICT, "inlet_fan_output": None},
        "settings": {
            "system_working_mode": 1,
            "pause": 0,
            "fan_speed": 60,
            "room_temperature_setpoint": 23.0,
            "dhw_temperature_setpoint": 50.0,
            "ventilation_mode": 0,
            "operation_mode": 2,
        },
        "targets": {
            "room_temperature": 23.0,
            "dhw_temperature": 48.0,
            "room_source": "user",
            "dhw_source": "schedule",
        },
        "schedule": SCHEDULE_RECORD_DICT,
    }
    # The restored override is checkpointed again with the current controller time.
    assert diagnostics["resolver_snapshot"] == {
        **snapshot,
        "saved_at": CONTROLLER_TIME_DICT,
    }
    assert hass_storage[key]["data"] == diagnostics["resolver_snapshot"]
