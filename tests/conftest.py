"""Fixtures for the Nilan CTS 700 integration tests.

The Modbus client and the CTS 700 device are always replaced with autospec mocks,
so no test can reach a socket. Real library models and the real target resolver
are used.
"""

import math
from functools import partial
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock, create_autospec, patch

import pytest
from aionilan import ModbusTcpClient
from aionilan.cts700 import CTS700, PauseOption, VentilationMode, js_round
from homeassistant.const import CONF_HOST
from pytest_homeassistant.common import MockConfigEntry

from custom_components.nilan_cts700.const import CONF_SCHEDULE, DOMAIN

from . import HOST, MAC, METADATA, READINGS, SETTINGS, TITLE, setup_integration

if TYPE_CHECKING:
    from collections.abc import Generator

    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant

DEVICE_MODULE = "custom_components.nilan_cts700.device"


def _tenths(celsius: float) -> float:
    """Return a temperature rounded to the tenths the controller stores."""
    return js_round(celsius * 10) / 10


def _set_pause_bit(device: MagicMock, bit: PauseOption, paused: bool) -> PauseOption:
    """Return the pause value a read-modify-write of one pause bit writes."""
    current = device.fetch_settings.return_value.pause
    return PauseOption((current | bit) if paused else (current & ~bit))


@pytest.fixture(autouse=True)
def mock_client_class() -> Generator[MagicMock]:
    """Replace the Modbus TCP client class with an autospec mock."""
    client = create_autospec(ModbusTcpClient, instance=True)
    client.connected = True
    client_class = create_autospec(ModbusTcpClient, return_value=client)
    with patch(f"{DEVICE_MODULE}.ModbusTcpClient", client_class):
        yield client_class


@pytest.fixture(autouse=True)
def mock_device_class() -> Generator[MagicMock]:
    """Replace the CTS 700 class with an autospec mock that answers like the harness."""
    device = create_autospec(CTS700, instance=True)
    device.fetch_metadata.return_value = METADATA
    device.fetch_readings.return_value = READINGS
    device.fetch_settings.return_value = SETTINGS
    device.fetch_active_week_program.return_value = None
    device.set_fan_speed.side_effect = math.floor
    device.set_room_temperature_setpoint.side_effect = _tenths
    device.set_dhw_temperature_setpoint.side_effect = _tenths
    device.set_ventilation_mode.side_effect = VentilationMode
    device.set_ventilation_paused.side_effect = partial(
        _set_pause_bit,
        device,
        PauseOption.VENTILATION,
    )
    device.set_dhw_paused.side_effect = partial(_set_pause_bit, device, PauseOption.DHW)
    device.reset_inlet_filter.return_value = None
    device.reset_outlet_filter.return_value = None
    device_class = create_autospec(CTS700, return_value=device)
    with patch(f"{DEVICE_MODULE}.CTS700", device_class):
        yield device_class


@pytest.fixture
def mock_client(mock_client_class: MagicMock) -> MagicMock:
    """Return the mocked Modbus TCP client that the integration creates."""
    client: MagicMock = mock_client_class.return_value
    return client


@pytest.fixture
def mock_device(mock_device_class: MagicMock) -> MagicMock:
    """Return the mocked CTS 700 device that the integration creates."""
    device: MagicMock = mock_device_class.return_value
    return device


@pytest.fixture
def schedule_option() -> bool:
    """Return the schedule option of the config entry; the harness default is off."""
    return False


@pytest.fixture
def mock_config_entry(schedule_option: bool) -> MockConfigEntry:
    """Return the config entry of the controller of the harness."""
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=MAC,
        data={CONF_HOST: HOST},
        options={CONF_SCHEDULE: schedule_option},
        title=TITLE,
    )


@pytest.fixture
async def init_integration(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
) -> MockConfigEntry:
    """Set up the integration with the harness defaults and return its entry.

    Time is frozen first, so polls only run when a test advances the clock.
    """
    await setup_integration(hass, mock_config_entry)
    return mock_config_entry


@pytest.fixture
def mock_setup_entry() -> Generator[AsyncMock]:
    """Keep a config flow from setting up (and later unloading) its new entry."""
    with (
        patch(
            "custom_components.nilan_cts700.async_setup_entry",
            new_callable=AsyncMock,
            return_value=None,
        ) as setup_entry,
        patch(
            "custom_components.nilan_cts700.async_unload_entry",
            new_callable=AsyncMock,
            return_value=None,
        ),
    ):
        yield setup_entry
