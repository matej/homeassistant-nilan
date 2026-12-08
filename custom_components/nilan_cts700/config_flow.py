"""Config flow for the Nilan CTS 700 integration."""

from typing import TYPE_CHECKING, Any, override

import probatio
from aionilan import (
    InvalidRegisterValueError,
    ModbusExceptionResponse,
    NilanConnectionError,
    NilanProtocolError,
)
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST
from homeassistant.core import callback
from homeassistant.data_entry_flow import AbortFlow
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.selector import BooleanSelector, TextSelector

from .const import CONF_SCHEDULE, DEFAULT_SCHEDULE, DEFAULT_TITLE, DOMAIN, LOGGER
from .device import async_probe, async_resolve_host

if TYPE_CHECKING:
    from aionilan.cts700 import Metadata

    from .coordinator import NilanConfigEntry

HOST_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_HOST): TextSelector(),
    }
)
OPTIONS_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_SCHEDULE, default=DEFAULT_SCHEDULE): BooleanSelector(),
    }
)
# An all-zero MAC address cannot identify the unit, so such a device is refused.
ZERO_MAC_ADDRESS = "00:00:00:00:00:00"


async def _async_probe(host: str) -> tuple[Metadata | None, str | None]:
    """Read the metadata of the controller at `host`, or the form error."""
    try:
        metadata = await async_probe(host)
    except NilanProtocolError, ModbusExceptionResponse, InvalidRegisterValueError:
        return None, "not_cts700"
    except NilanConnectionError:
        return None, "cannot_connect"
    except Exception:
        LOGGER.exception("Unexpected error while probing the controller")
        return None, "unknown"
    if metadata.mac_address == ZERO_MAC_ADDRESS:
        return None, "not_cts700"
    return metadata, None


class NilanConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for a Nilan CTS 700 controller."""

    VERSION = 1
    MINOR_VERSION = 1

    @staticmethod
    @callback
    @override
    def async_get_options_flow(config_entry: ConfigEntry) -> NilanOptionsFlow:
        """Return the options flow handler."""
        return NilanOptionsFlow()

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle a flow initiated by the user."""
        if user_input is None:
            return self._async_show_host_form("user")
        host = user_input[CONF_HOST].strip()
        if not host:
            errors = {CONF_HOST: "invalid_host"}
            return self._async_show_host_form("user", host, errors)
        # The controller accepts a single client: never probe an address in use.
        await self._async_abort_if_host_configured(host)
        metadata, error = await _async_probe(host)
        if metadata is None:
            errors = {"base": error or "unknown"}
            return self._async_show_host_form("user", host, errors)
        await self.async_set_unique_id(format_mac(metadata.mac_address))
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=DEFAULT_TITLE,
            data={CONF_HOST: host},
            options={CONF_SCHEDULE: DEFAULT_SCHEDULE},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle a change of the controller address."""
        entry: NilanConfigEntry = self._get_reconfigure_entry()
        current_host: str = entry.data[CONF_HOST]
        if user_input is None:
            return self._async_show_host_form("reconfigure", current_host)
        host = user_input[CONF_HOST].strip()
        if not host:
            errors = {CONF_HOST: "invalid_host"}
            return self._async_show_host_form("reconfigure", host, errors)
        if host == current_host:
            return self.async_update_reload_and_abort(
                entry,
                data_updates={CONF_HOST: host},
            )
        await self._async_abort_if_host_configured(host, entry)
        if entry.state is ConfigEntryState.LOADED:
            # Free the controller's single connection in case the new address is
            # the same unit; the running client reconnects by itself if this fails.
            await entry.runtime_data.client.disconnect()
        metadata, error = await _async_probe(host)
        if metadata is None:
            errors = {"base": error or "unknown"}
            return self._async_show_host_form("reconfigure", host, errors)
        await self.async_set_unique_id(format_mac(metadata.mac_address))
        self._abort_if_unique_id_mismatch(reason="wrong_device")
        return self.async_update_reload_and_abort(
            entry,
            data_updates={CONF_HOST: host},
        )

    async def _async_abort_if_host_configured(
        self,
        host: str,
        reconfigured: ConfigEntry | None = None,
    ) -> None:
        """Abort if another entry already uses `host`, before any I/O to it.

        Compare the host names, ignoring case, and then the addresses they resolve
        to, so a host name and the IP address of a configured controller match.
        """
        others = [
            entry
            for entry in self._async_current_entries(include_ignore=False)
            if reconfigured is None or entry.entry_id != reconfigured.entry_id
        ]
        hosts = {str(entry.data[CONF_HOST]).casefold() for entry in others}
        if host.casefold() in hosts:
            raise AbortFlow("already_configured")
        addresses = await async_resolve_host(host)
        if not addresses:
            return
        for other_host in hosts:
            if addresses & await async_resolve_host(other_host):
                raise AbortFlow("already_configured")

    @callback
    def _async_show_host_form(
        self,
        step_id: str,
        host: str | None = None,
        errors: dict[str, str] | None = None,
    ) -> ConfigFlowResult:
        """Show the form that asks for the controller address."""
        suggested = None if host is None else {CONF_HOST: host}
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(HOST_SCHEMA, suggested),
            errors=errors,
        )


class NilanOptionsFlow(OptionsFlowWithReload):
    """Handle the options of a Nilan CTS 700 config entry."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage whether the week schedule is read."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA,
                self.config_entry.options,
            ),
        )
