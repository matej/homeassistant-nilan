"""Tests for the filter reset buttons of the Nilan CTS 700 integration."""

from typing import TYPE_CHECKING

import pytest
from aionilan import NilanWriteError
from homeassistant.components.button import SERVICE_PRESS
from homeassistant.const import ATTR_ENTITY_ID, EntityCategory, Platform
from homeassistant.exceptions import HomeAssistantError

from . import INLET_BUTTON_ENTITY_ID, MAC, OUTLET_BUTTON_ENTITY_ID, async_poll

if TYPE_CHECKING:
    from unittest.mock import MagicMock

    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_registry import EntityRegistry


async def _async_press(hass: HomeAssistant, entity_id: str) -> None:
    """Press a button."""
    await hass.services.async_call(
        Platform.BUTTON,
        SERVICE_PRESS,
        {ATTR_ENTITY_ID: entity_id},
        blocking=True,
    )


@pytest.mark.usefixtures("init_integration")
async def test_entities(entity_registry: EntityRegistry) -> None:
    """Test the buttons are configuration entities with persistent unique IDs."""
    for entity_id, key in (
        (INLET_BUTTON_ENTITY_ID, "reset_inlet_filter"),
        (OUTLET_BUTTON_ENTITY_ID, "reset_outlet_filter"),
    ):
        entry = entity_registry.async_get(entity_id)
        assert entry is not None
        assert entry.unique_id == f"{MAC}_{key}"
        assert entry.translation_key == key
        assert entry.entity_category == EntityCategory.CONFIG
        assert entry.disabled_by is None


@pytest.mark.usefixtures("init_integration")
async def test_press_resets_filters(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_device: MagicMock,
) -> None:
    """Test the buttons reset the matching filter counter (Acc test:498)."""
    await _async_press(hass, INLET_BUTTON_ENTITY_ID)

    mock_device.reset_inlet_filter.assert_awaited_once_with()
    mock_device.reset_outlet_filter.assert_not_called()

    await _async_press(hass, OUTLET_BUTTON_ENTITY_ID)

    mock_device.reset_inlet_filter.assert_awaited_once_with()
    mock_device.reset_outlet_filter.assert_awaited_once_with()
    # The filter sensors are refreshed shortly after a reset.
    await async_poll(hass, freezer, 2)
    assert mock_device.fetch_readings.await_count == 2


@pytest.mark.usefixtures("init_integration")
async def test_press_failure_raises_homeassistant_error(
    hass: HomeAssistant,
    mock_device: MagicMock,
) -> None:
    """Test a rejected reset reports the readable reason."""
    mock_device.reset_outlet_filter.side_effect = NilanWriteError(4757, 1, 0)

    with pytest.raises(HomeAssistantError) as exc_info:
        await _async_press(hass, OUTLET_BUTTON_ENTITY_ID)

    assert exc_info.value.translation_key == "command_failed"
    assert exc_info.value.translation_placeholders is not None
    assert exc_info.value.translation_placeholders["error"]
