"""Fan platform for the Nilan CTS 700 integration."""

from typing import TYPE_CHECKING, Any, override

from aionilan.cts700 import FAN_SPEED_MIN
from homeassistant.components.fan import FanEntity, FanEntityFeature

from .entity import NilanEntity

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import NilanConfigEntry, NilanCoordinator

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NilanConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the ventilation fan of a Nilan CTS 700 controller."""
    async_add_entities([NilanFan(entry.runtime_data)])


class NilanFan(NilanEntity, FanEntity):
    """Ventilation of the Compact P.

    The speed is the effective inlet fan output, not the user target, and turning
    the fan off pauses ventilation.
    """

    _attr_translation_key = "ventilation"
    _attr_supported_features = (
        FanEntityFeature.SET_SPEED
        | FanEntityFeature.TURN_ON
        | FanEntityFeature.TURN_OFF
    )
    _attr_speed_count = 100

    def __init__(self, coordinator: NilanCoordinator) -> None:
        """Initialize the fan entity."""
        super().__init__(coordinator, "ventilation")

    @property
    @override
    def is_on(self) -> bool:
        """Return whether ventilation runs, that is, it is not paused."""
        return not self.coordinator.data.settings.ventilation_paused

    @property
    @override
    def percentage(self) -> int | None:
        """Return the effective fan speed (Acc:446-448).

        This is the inlet fan output, or the user target while the output is
        unavailable, and 0 while ventilation is paused. The speed is unknown while
        ventilation is on but the fan stands still: the unit takes minutes to restart
        it after a pause. HomeKit Bridge would store "on at 0 %" as 1 %, and Apple
        Home could then restore that as the speed.
        """
        data = self.coordinator.data
        if data.settings.ventilation_paused:
            return 0
        if data.readings.inlet_fan_output is not None:
            return data.readings.inlet_fan_output or None
        return data.settings.fan_speed

    @override
    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs: Any,
    ) -> None:
        """Resume ventilation, at the given speed when one is requested."""
        if percentage == 0:
            await self.async_turn_off()
            return
        await self.coordinator.async_set_ventilation_paused(False)
        if percentage is not None:
            await self.coordinator.async_set_fan_speed(max(FAN_SPEED_MIN, percentage))

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Pause ventilation (Acc:145-149)."""
        await self.coordinator.async_set_ventilation_paused(True)

    @override
    async def async_set_percentage(self, percentage: int) -> None:
        """Set the user fan speed target; 0 % pauses ventilation instead.

        Requests below the controller minimum of 20 % are raised to it (Acc:133-142).
        A request while ventilation is paused resumes it first, because HomeKit
        Bridge does not turn the fan on when it changes the speed of a stopped fan.
        """
        if percentage == 0:
            await self.coordinator.async_set_ventilation_paused(True)
            return
        if self.coordinator.data.settings.ventilation_paused:
            await self.coordinator.async_set_ventilation_paused(False)
        await self.coordinator.async_set_fan_speed(max(FAN_SPEED_MIN, percentage))
