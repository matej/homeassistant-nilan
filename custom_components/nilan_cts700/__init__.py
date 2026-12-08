"""The Nilan CTS 700 integration."""

from typing import TYPE_CHECKING, Any

from aionilan import NilanError
from homeassistant.const import CONF_HOST, EVENT_HOMEASSISTANT_STOP
from homeassistant.core import callback
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.storage import Store

from .const import DOMAIN, PLATFORMS, STORAGE_KEY, STORAGE_VERSION
from .coordinator import NilanConfigEntry, NilanCoordinator
from .device import create_device

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


async def async_setup_entry(hass: HomeAssistant, entry: NilanConfigEntry) -> None:
    """Connect to the controller, poll it once and set up the platforms."""
    client, device = create_device(entry.data[CONF_HOST])
    try:
        await client.connect()
        metadata = await device.fetch_metadata()
    except NilanError as err:
        await client.close()
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
            translation_placeholders={"error": str(err)},
        ) from err

    if format_mac(metadata.mac_address) != entry.unique_id:
        # The address now belongs to another unit; the user has to reconfigure.
        await client.close()
        raise ConfigEntryError(
            translation_domain=DOMAIN,
            translation_key="wrong_device",
        )

    coordinator = NilanCoordinator(hass, entry, client, device, metadata)
    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        await client.close()
        raise

    entry.runtime_data = coordinator
    # Home Assistant does not unload config entries when it stops, so checkpoint
    # the override snapshot and close the connection on the stop event as well.
    remove_stop_listener = hass.bus.async_listen_once(
        EVENT_HOMEASSISTANT_STOP,
        coordinator.async_handle_stop,
    )

    @callback
    def _async_remove_stop_listener() -> None:
        """Remove the stop listener unless it already fired and removed itself."""
        if not coordinator.stop_event_received:
            remove_stop_listener()

    entry.async_on_unload(_async_remove_stop_listener)
    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
        # Home Assistant does not call async_unload_entry for a setup that raised,
        # so release the controller's only Modbus connection here.
        await coordinator.async_stop()
        raise


async def async_unload_entry(hass: HomeAssistant, entry: NilanConfigEntry) -> None:
    """Unload the platforms, then checkpoint the snapshot and disconnect."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
    await entry.runtime_data.async_stop()


async def async_remove_entry(hass: HomeAssistant, entry: NilanConfigEntry) -> None:
    """Remove the stored override snapshot of a deleted config entry."""
    store: Store[dict[str, Any]] = Store(
        hass,
        STORAGE_VERSION,
        STORAGE_KEY.format(entry_id=entry.entry_id),
    )
    await store.async_remove()
