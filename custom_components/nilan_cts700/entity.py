"""Base entity for the Nilan CTS 700 integration."""

from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER, MODEL, MODEL_ID
from .coordinator import NilanCoordinator


class NilanEntity(CoordinatorEntity[NilanCoordinator]):
    """Entity of a Compact P with a CTS 700 controller."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: NilanCoordinator, key: str) -> None:
        """Initialize the entity; `key` is the persistent unique ID suffix."""
        super().__init__(coordinator)
        # The formatted MAC address equals the config entry unique ID.
        mac_address = coordinator.mac_address
        self._attr_unique_id = f"{mac_address}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, mac_address)},
            connections={(CONNECTION_NETWORK_MAC, mac_address)},
            manufacturer=MANUFACTURER,
            model=MODEL,
            model_id=MODEL_ID,
            name=coordinator.config_entry.title,
            sw_version=coordinator.metadata.software_version,
        )
