"""Diagnostics support for the Nilan CTS 700 integration."""

from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from aionilan import __version__ as aionilan_version
from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .coordinator import NilanConfigEntry

TO_REDACT = {CONF_HOST, "unique_id", "mac_address", "title"}


def _error_type(err: BaseException | None) -> str | None:
    """Return the type of the error behind a failed poll, never its message.

    Connection error messages come from the socket layer and can contain the
    controller's address, which diagnostics must not reveal.
    """
    if err is None:
        return None
    return type(err.__cause__ or err).__name__


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: NilanConfigEntry,
) -> dict[str, Any]:
    """Return diagnostics for a config entry, without talking to the controller."""
    coordinator = entry.runtime_data
    return {
        "entry": async_redact_data(
            {
                "title": entry.title,
                "unique_id": entry.unique_id,
                "data": dict(entry.data),
                "options": dict(entry.options),
                "version": entry.version,
                "minor_version": entry.minor_version,
            },
            TO_REDACT,
        ),
        "library_version": aionilan_version,
        "metadata": async_redact_data(asdict(coordinator.metadata), TO_REDACT),
        "coordinator": {
            "last_update_success": coordinator.last_update_success,
            "last_exception": _error_type(coordinator.last_exception),
            "connected": coordinator.client.connected,
            "active_warnings": sorted(coordinator.active_warnings),
            "restore_attempted": coordinator.restore_attempted,
            "schedule_enabled": coordinator.schedule_enabled,
        },
        "data": asdict(coordinator.data) if coordinator.data else None,
        "resolver_snapshot": coordinator.stored_snapshot,
    }
