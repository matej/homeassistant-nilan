"""Water heater platform for the Nilan CTS 700 integration."""

from typing import TYPE_CHECKING, Any, override

from aionilan.cts700 import DHW_SETPOINT_MAX, DHW_SETPOINT_MIN
from homeassistant.components.water_heater import (
    ATTR_OPERATION_MODE,
    STATE_HEAT_PUMP,
    WaterHeaterEntity,
    WaterHeaterEntityFeature,
)
from homeassistant.const import (
    ATTR_TEMPERATURE,
    PRECISION_TENTHS,
    STATE_OFF,
    UnitOfTemperature,
)

from .const import DHW_TEMPERATURE_STEP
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
    """Set up the hot water heater of a Nilan CTS 700 controller."""
    async_add_entities([NilanWaterHeater(entry.runtime_data)])


class NilanWaterHeater(NilanEntity, WaterHeaterEntity):
    """Domestic hot water of the Compact P.

    The heater is off while hot water production is paused and heats otherwise,
    because the controller does not report reliably when it heats water (Acc:436-444).
    The two operation modes mirror on and off: Home Assistant's card and scenes can
    only switch a water heater through its modes.
    """

    _attr_translation_key = "hot_water"
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_supported_features = (
        WaterHeaterEntityFeature.TARGET_TEMPERATURE
        | WaterHeaterEntityFeature.OPERATION_MODE
        | WaterHeaterEntityFeature.ON_OFF
    )
    _attr_min_temp = DHW_SETPOINT_MIN
    _attr_max_temp = DHW_SETPOINT_MAX
    _attr_target_temperature_step = DHW_TEMPERATURE_STEP
    _attr_precision = PRECISION_TENTHS

    def __init__(self, coordinator: NilanCoordinator) -> None:
        """Initialize the water heater entity."""
        super().__init__(coordinator, "hot_water")
        self._attr_operation_list = [STATE_HEAT_PUMP, STATE_OFF]

    @property
    @override
    def current_operation(self) -> str:
        """Return off while hot water production is paused, else heat pump."""
        if self.coordinator.data.settings.dhw_paused:
            return STATE_OFF
        return STATE_HEAT_PUMP

    @property
    @override
    def native_current_temperature(self) -> float:
        """Return the temperature at the top of the hot water tank."""
        return self.coordinator.data.readings.dhw_tank_top_temperature

    @property
    @override
    def native_target_temperature(self) -> float:
        """Return the scheduled hot water target, or the user target if overridden."""
        return self.coordinator.data.targets.dhw_temperature

    @override
    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set the operation mode, when one is given, and the temperature target."""
        if (operation_mode := kwargs.get(ATTR_OPERATION_MODE)) is not None:
            await self.async_handle_set_operation_mode(operation_mode)
        await self.coordinator.async_set_dhw_temperature(kwargs[ATTR_TEMPERATURE])

    @override
    async def async_set_operation_mode(self, operation_mode: str) -> None:
        """Pause hot water production for off and resume it for heat pump."""
        await self.coordinator.async_set_dhw_paused(operation_mode == STATE_OFF)

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Resume hot water production."""
        await self.coordinator.async_set_dhw_paused(False)

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Pause hot water production."""
        await self.coordinator.async_set_dhw_paused(True)
