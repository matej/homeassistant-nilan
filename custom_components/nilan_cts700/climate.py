"""Climate platform for the Nilan CTS 700 integration."""

from typing import TYPE_CHECKING, Any, Final, override

from aionilan.cts700 import (
    ROOM_SETPOINT_MAX,
    ROOM_SETPOINT_MIN,
    OperationMode,
    VentilationMode,
)
from homeassistant.components.climate import (
    ATTR_HVAC_MODE,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, PRECISION_TENTHS, UnitOfTemperature

from .const import ROOM_TEMPERATURE_STEP
from .entity import NilanEntity

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import NilanConfigEntry, NilanCoordinator

PARALLEL_UPDATES = 1

# Forced ventilation mode (register 2402) to HVAC mode, Acc:406-421.
HVAC_MODES: Final = {
    VentilationMode.AUTO: HVACMode.HEAT_COOL,
    VentilationMode.COOLING: HVACMode.COOL,
    VentilationMode.HEATING: HVACMode.HEAT,
}
VENTILATION_MODES: Final = {hvac: forced for forced, hvac in HVAC_MODES.items()}
# Current regulation mode (register 5432) to HVAC action, Acc:422-432. The other
# modes (undefined, ventilation, hot water) are idle for the room.
HVAC_ACTIONS: Final = {
    OperationMode.COOLING: HVACAction.COOLING,
    OperationMode.HEATING: HVACAction.HEATING,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NilanConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the climate entity of a Nilan CTS 700 controller."""
    async_add_entities([NilanClimate(entry.runtime_data)])


class NilanClimate(NilanEntity, ClimateEntity):
    """Room temperature target and ventilation mode of the Compact P."""

    _attr_name = None
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_OFF
        | ClimateEntityFeature.TURN_ON
    )
    _attr_min_temp = ROOM_SETPOINT_MIN
    _attr_max_temp = ROOM_SETPOINT_MAX
    _attr_target_temperature_step = ROOM_TEMPERATURE_STEP
    _attr_precision = PRECISION_TENTHS

    def __init__(self, coordinator: NilanCoordinator) -> None:
        """Initialize the climate entity."""
        super().__init__(coordinator, "climate")
        self._attr_hvac_modes = [
            HVACMode.OFF,
            HVACMode.HEAT,
            HVACMode.COOL,
            HVACMode.HEAT_COOL,
        ]

    @property
    @override
    def hvac_mode(self) -> HVACMode:
        """Return off while ventilation is paused, else the forced mode."""
        settings = self.coordinator.data.settings
        if settings.ventilation_paused:
            return HVACMode.OFF
        return HVAC_MODES[settings.ventilation_mode]

    @property
    @override
    def hvac_action(self) -> HVACAction:
        """Return what the unit currently does for the room."""
        settings = self.coordinator.data.settings
        if settings.ventilation_paused:
            return HVACAction.OFF
        return HVAC_ACTIONS.get(settings.operation_mode, HVACAction.IDLE)

    @property
    @override
    def native_current_temperature(self) -> float:
        """Return the room temperature."""
        return self.coordinator.data.readings.room_temperature

    @property
    @override
    def native_target_temperature(self) -> float:
        """Return the scheduled room target, or the user target while overridden."""
        return self.coordinator.data.targets.room_temperature

    @property
    @override
    def current_humidity(self) -> int:
        """Return the relative humidity."""
        return self.coordinator.data.readings.humidity

    @override
    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Pause ventilation, or resume it and force the matching mode."""
        if hvac_mode == HVACMode.OFF:
            await self.coordinator.async_set_ventilation_paused(True)
            return
        # The mode is written only if resuming succeeded (Acc:197-204).
        await self.coordinator.async_set_ventilation_paused(False)
        await self.coordinator.async_set_ventilation_mode(VENTILATION_MODES[hvac_mode])

    @override
    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set the room temperature target, after the HVAC mode when one is given."""
        if (hvac_mode := kwargs.get(ATTR_HVAC_MODE)) is not None:
            # The set_temperature action does not change the mode by itself.
            await self.async_handle_set_hvac_mode_service(hvac_mode)
        if (temperature := kwargs.get(ATTR_TEMPERATURE)) is not None:
            await self.coordinator.async_set_room_temperature(temperature)

    @override
    async def async_turn_on(self) -> None:
        """Resume ventilation in the mode stored on the controller."""
        await self.coordinator.async_set_ventilation_paused(False)

    @override
    async def async_turn_off(self) -> None:
        """Pause ventilation."""
        await self.coordinator.async_set_ventilation_paused(True)
