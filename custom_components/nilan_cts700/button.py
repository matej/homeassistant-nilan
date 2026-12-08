"""Button platform for the Nilan CTS 700 integration."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, override

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory

from .entity import NilanEntity

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import NilanConfigEntry, NilanCoordinator

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class NilanButtonEntityDescription(ButtonEntityDescription):
    """Describes a filter reset button of a Nilan CTS 700 controller."""

    inlet: bool


BUTTONS: tuple[NilanButtonEntityDescription, ...] = (
    NilanButtonEntityDescription(
        key="reset_inlet_filter",
        translation_key="reset_inlet_filter",
        entity_category=EntityCategory.CONFIG,
        inlet=True,
    ),
    NilanButtonEntityDescription(
        key="reset_outlet_filter",
        translation_key="reset_outlet_filter",
        entity_category=EntityCategory.CONFIG,
        inlet=False,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NilanConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the filter reset buttons of a Nilan CTS 700 controller."""
    coordinator = entry.runtime_data
    async_add_entities(NilanButton(coordinator, description) for description in BUTTONS)


class NilanButton(NilanEntity, ButtonEntity):
    """Button that resets the elapsed-time counter of a filter."""

    entity_description: NilanButtonEntityDescription

    def __init__(
        self,
        coordinator: NilanCoordinator,
        description: NilanButtonEntityDescription,
    ) -> None:
        """Initialize the button."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @override
    async def async_press(self) -> None:
        """Reset the filter counter on the controller (Acc:75-88)."""
        await self.coordinator.async_reset_filter(inlet=self.entity_description.inlet)
