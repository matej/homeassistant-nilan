"""Sensor platform for the Nilan CTS 700 integration."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, override

from aionilan.cts700 import (
    FilterStatus,
    OperationMode,
    SystemWorkingMode,
    TargetSource,
)
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfTemperature,
    UnitOfTime,
)

from .entity import NilanEntity

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
    from homeassistant.helpers.typing import StateType

    from .coordinator import CTS700Data, NilanConfigEntry, NilanCoordinator

PARALLEL_UPDATES = 0

OPERATION_MODES: Final = {
    OperationMode.UNDEFINED: "undefined",
    OperationMode.COOLING: "cooling",
    OperationMode.HEATING: "heating",
    OperationMode.VENTILATION: "ventilation",
    OperationMode.DHW: "hot_water",
}
WORKING_MODES: Final = {mode: mode.name.lower() for mode in SystemWorkingMode}
TARGET_SOURCES: Final = [source.value for source in TargetSource]


@dataclass(frozen=True, kw_only=True)
class NilanSensorEntityDescription(SensorEntityDescription):
    """Describes a Nilan CTS 700 sensor."""

    value_fn: Callable[[CTS700Data], StateType]


def _working_mode(data: CTS700Data) -> str | None:
    """Return the system working mode, or None while it is unavailable."""
    mode = data.settings.system_working_mode
    return None if mode is None else WORKING_MODES[mode]


def _filter_life(status: FilterStatus | None) -> int | None:
    """Return the remaining filter life in percent."""
    return None if status is None else status.life_percent


def _filter_days(status: FilterStatus | None) -> int | None:
    """Return the days left until the filter is due for a change."""
    return None if status is None else status.remaining_days


SENSORS: tuple[NilanSensorEntityDescription, ...] = (
    NilanSensorEntityDescription(
        key="room_temperature",
        translation_key="room_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.readings.room_temperature,
    ),
    NilanSensorEntityDescription(
        key="outdoor_temperature",
        translation_key="outdoor_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.readings.outdoor_temperature,
    ),
    NilanSensorEntityDescription(
        key="panel_temperature",
        translation_key="panel_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.readings.panel_temperature,
    ),
    NilanSensorEntityDescription(
        key="hot_water_temperature",
        translation_key="hot_water_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.readings.dhw_tank_top_temperature,
    ),
    NilanSensorEntityDescription(
        key="humidity",
        device_class=SensorDeviceClass.HUMIDITY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.readings.humidity,
    ),
    NilanSensorEntityDescription(
        key="operation_mode",
        translation_key="operation_mode",
        device_class=SensorDeviceClass.ENUM,
        options=list(OPERATION_MODES.values()),
        value_fn=lambda data: OPERATION_MODES[data.settings.operation_mode],
    ),
    NilanSensorEntityDescription(
        key="system_working_mode",
        translation_key="system_working_mode",
        device_class=SensorDeviceClass.ENUM,
        options=list(WORKING_MODES.values()),
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_working_mode,
    ),
    NilanSensorEntityDescription(
        key="fan_speed_setpoint",
        translation_key="fan_speed_setpoint",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.settings.fan_speed,
    ),
    NilanSensorEntityDescription(
        key="inlet_fan_output",
        translation_key="inlet_fan_output",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda data: data.readings.inlet_fan_output,
    ),
    NilanSensorEntityDescription(
        key="inlet_filter_life",
        translation_key="inlet_filter_life",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: _filter_life(data.readings.inlet_filter),
    ),
    NilanSensorEntityDescription(
        key="outlet_filter_life",
        translation_key="outlet_filter_life",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: _filter_life(data.readings.outlet_filter),
    ),
    NilanSensorEntityDescription(
        key="inlet_filter_days_remaining",
        translation_key="inlet_filter_days_remaining",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.DAYS,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: _filter_days(data.readings.inlet_filter),
    ),
    NilanSensorEntityDescription(
        key="outlet_filter_days_remaining",
        translation_key="outlet_filter_days_remaining",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.DAYS,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: _filter_days(data.readings.outlet_filter),
    ),
    NilanSensorEntityDescription(
        key="room_target_source",
        translation_key="room_target_source",
        device_class=SensorDeviceClass.ENUM,
        options=TARGET_SOURCES,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda data: data.targets.room_source.value,
    ),
    NilanSensorEntityDescription(
        key="hot_water_target_source",
        translation_key="hot_water_target_source",
        device_class=SensorDeviceClass.ENUM,
        options=TARGET_SOURCES,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda data: data.targets.dhw_source.value,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NilanConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors of a Nilan CTS 700 controller."""
    coordinator = entry.runtime_data
    async_add_entities(NilanSensor(coordinator, description) for description in SENSORS)


class NilanSensor(NilanEntity, SensorEntity):
    """Sensor of the Compact P."""

    entity_description: NilanSensorEntityDescription

    def __init__(
        self,
        coordinator: NilanCoordinator,
        description: NilanSensorEntityDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    @override
    def native_value(self) -> StateType:
        """Return the value of the sensor."""
        return self.entity_description.value_fn(self.coordinator.data)
