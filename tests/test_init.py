"""Tests for setting up, unloading and removing the Nilan CTS 700 integration."""

from dataclasses import replace
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import patch

import pytest
from aionilan import ModbusExceptionResponse, NilanConnectionError
from aionilan.cts700 import Metadata
from homeassistant.components.climate import SERVICE_SET_TEMPERATURE
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_TEMPERATURE,
    EVENT_HOMEASSISTANT_STOP,
    Platform,
)
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceRegistry
from homeassistant.helpers.entity_registry import (
    EntityRegistry,
    async_entries_for_config_entry,
)

from custom_components.nilan_cts700.const import DOMAIN

from . import (
    AUTO_SETTINGS,
    CLIMATE_ENTITY_ID,
    FAN_ENTITY_ID,
    HOST,
    INLET_BUTTON_ENTITY_ID,
    MAC,
    OUTLET_BUTTON_ENTITY_ID,
    READINGS,
    SCHEDULE_RECORD,
    TITLE,
    WATER_HEATER_ENTITY_ID,
    async_poll,
    controller_time,
    get_coordinator,
    setup_integration,
    storage_key,
)

if TYPE_CHECKING:
    from unittest.mock import MagicMock

    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry


async def test_device_registry_has_mac_and_firmware(
    device_registry: DeviceRegistry,
    init_integration: MockConfigEntry,
    mock_client: MagicMock,
    mock_device: MagicMock,
) -> None:
    """Test the metadata read after connecting identifies the device (Acc test:188)."""
    mock_client.connect.assert_awaited_once()
    mock_device.fetch_metadata.assert_awaited_once()
    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, MAC), init_integration.entry_id
    )
    assert device is not None
    assert device.connections == {(CONNECTION_NETWORK_MAC, MAC)}
    assert device.manufacturer == "Nilan"
    assert device.model == "Compact P"
    assert device.model_id == "CTS 700"
    assert device.name == TITLE
    assert device.sw_version == "1.2.3"
    assert device.config_entry_id == init_integration.entry_id


async def test_entities_have_persistent_unique_ids(
    device_registry: DeviceRegistry,
    entity_registry: EntityRegistry,
    init_integration: MockConfigEntry,
) -> None:
    """Test every entity belongs to the device and keeps its unique ID suffix."""
    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, MAC), init_integration.entry_id
    )
    assert device is not None
    entries = async_entries_for_config_entry(entity_registry, init_integration.entry_id)
    unique_ids = {entry.entity_id: entry.unique_id for entry in entries}

    assert len(unique_ids) == 20
    assert all(entry.device_id == device.id for entry in entries)
    assert unique_ids[CLIMATE_ENTITY_ID] == f"{MAC}_climate"
    assert unique_ids[FAN_ENTITY_ID] == f"{MAC}_ventilation"
    assert unique_ids[WATER_HEATER_ENTITY_ID] == f"{MAC}_hot_water"
    assert unique_ids[INLET_BUTTON_ENTITY_ID] == f"{MAC}_reset_inlet_filter"
    assert unique_ids[OUTLET_BUTTON_ENTITY_ID] == f"{MAC}_reset_outlet_filter"


@pytest.mark.usefixtures("init_integration")
async def test_client_uses_controller_defaults(
    mock_client_class: MagicMock,
    mock_device_class: MagicMock,
    mock_client: MagicMock,
) -> None:
    """Test the client uses port 502, unit 1, a 5 s timeout and a 10 s delay."""
    mock_client_class.assert_called_once_with(
        HOST,
        port=502,
        unit_id=1,
        timeout=5.0,
        reconnect_delay=10.0,
    )
    mock_device_class.assert_called_once_with(mock_client)


async def test_setup_retry_when_connect_fails(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_device: MagicMock,
) -> None:
    """Test a failed connection retries the setup later and closes the client."""
    mock_client.connect.side_effect = NilanConnectionError("Connection refused.")

    await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY
    assert mock_config_entry.error_reason_translation_key == "cannot_connect"
    placeholders = mock_config_entry.error_reason_translation_placeholders
    assert placeholders == {"error": "Connection refused."}
    mock_client.close.assert_awaited_once()
    mock_device.fetch_metadata.assert_not_awaited()


async def test_setup_retry_when_metadata_read_fails(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_device: MagicMock,
) -> None:
    """Test a rejected metadata read retries the setup later and closes the client."""
    mock_device.fetch_metadata.side_effect = ModbusExceptionResponse(3, 2)

    await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY
    assert mock_config_entry.error_reason_translation_key == "cannot_connect"
    mock_client.close.assert_awaited_once()
    mock_device.fetch_readings.assert_not_awaited()


async def test_setup_error_when_mac_address_differs(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_device: MagicMock,
) -> None:
    """Test another unit at the configured address fails the setup for good."""
    mock_device.fetch_metadata.return_value = Metadata(
        mac_address="66:77:88:99:AA:BB",
        software_version="1.2.3",
    )

    await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.SETUP_ERROR
    assert mock_config_entry.error_reason_translation_key == "wrong_device"
    mock_client.close.assert_awaited_once()
    mock_device.fetch_readings.assert_not_awaited()


async def test_first_poll_failure_closes_client(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
    mock_device: MagicMock,
) -> None:
    """Test a failing first poll retries the setup later and closes the client."""
    mock_device.fetch_readings.side_effect = NilanConnectionError("Timed out.")

    await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY
    mock_client.close.assert_awaited_once()


async def test_platform_setup_failure_closes_client(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Test a failure while setting up the platforms releases the connection."""
    with patch.object(
        hass.config_entries,
        "async_forward_entry_setups",
        side_effect=RuntimeError("Platform setup failed"),
    ):
        await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.SETUP_ERROR
    mock_client.close.assert_awaited_once()


async def test_unload_closes_client_and_stops_polling(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    init_integration: MockConfigEntry,
    mock_client: MagicMock,
    mock_device: MagicMock,
) -> None:
    """Test unloading closes the connection and ends polling (Acc test:669)."""
    assert init_integration.state is ConfigEntryState.LOADED

    assert await hass.config_entries.async_unload(init_integration.entry_id)
    await hass.async_block_till_done()
    await async_poll(hass, freezer, 20)

    assert init_integration.state is ConfigEntryState.NOT_LOADED
    mock_client.close.assert_awaited_once()
    assert mock_device.fetch_readings.await_count == 1


@pytest.mark.parametrize("schedule_option", [True])
async def test_homeassistant_stop_persists_and_closes(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
    mock_config_entry: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test stopping saves an active override and disconnects (Acc test:669).

    Home Assistant does not unload config entries when it stops.
    """
    mock_device.fetch_settings.return_value = AUTO_SETTINGS
    mock_device.fetch_active_week_program.return_value = SCHEDULE_RECORD
    await setup_integration(hass, mock_config_entry)
    await hass.services.async_call(
        Platform.CLIMATE,
        SERVICE_SET_TEMPERATURE,
        {ATTR_ENTITY_ID: CLIMATE_ENTITY_ID, ATTR_TEMPERATURE: 23},
        blocking=True,
    )
    mock_device.fetch_settings.return_value = replace(
        AUTO_SETTINGS,
        room_temperature_setpoint=23.0,
    )
    await async_poll(hass, freezer, 2)
    key = storage_key(mock_config_entry)
    assert hass_storage[key]["data"]["saved_at"]["minute"] == 2

    # The override state is unchanged, so a poll in the next minutes saves nothing.
    mock_device.fetch_readings.return_value = replace(
        READINGS,
        controller_time=controller_time(minute=4),
    )
    await async_poll(hass, freezer)
    assert hass_storage[key]["data"]["saved_at"]["minute"] == 2

    client = cast("MagicMock", get_coordinator(mock_config_entry).client)
    client.close.assert_not_awaited()

    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()

    assert hass_storage[key]["data"]["saved_at"]["minute"] == 4
    assert hass_storage[key]["data"]["user_overrides"]["room_temperature"] is True
    client.close.assert_awaited_once()

    # The fired once-listener removed itself, so unloading must not remove it again.
    await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_config_entry.state is ConfigEntryState.NOT_LOADED
    assert "Unable to remove unknown job listener" not in caplog.text
    client.close.assert_awaited_once()


async def test_remove_entry_removes_store(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    init_integration: MockConfigEntry,
) -> None:
    """Test removing the config entry removes its stored override snapshot."""
    key = storage_key(init_integration)
    hass_storage[key] = {"version": 1, "minor_version": 1, "key": key, "data": {}}

    await hass.config_entries.async_remove(init_integration.entry_id)
    await hass.async_block_till_done()

    assert key not in hass_storage
