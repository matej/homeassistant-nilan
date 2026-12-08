"""Tests for the config, reconfigure and options flows."""

import asyncio
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import pytest
from aionilan import (
    DEFAULT_RECONNECT_DELAY,
    InvalidRegisterValueError,
    ModbusExceptionResponse,
    NilanConnectionError,
    NilanProtocolError,
    NilanTimeoutError,
)
from aionilan.cts700 import Metadata
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState, ConfigFlowResult
from homeassistant.const import CONF_HOST
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry

from custom_components.nilan_cts700.const import CONF_SCHEDULE, DOMAIN
from custom_components.nilan_cts700.device import PROBE_TIMEOUT

from . import (
    HOST,
    MAC,
    METADATA,
    OTHER_HOST,
    TITLE,
    get_coordinator,
    suggested_value,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

OTHER_MAC = "66:77:88:99:AA:BB"


async def _async_start_user_flow(hass: HomeAssistant) -> ConfigFlowResult:
    """Start a user flow and return its form."""
    return await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_USER},
    )


async def _async_submit_host(
    hass: HomeAssistant,
    result: ConfigFlowResult,
    host: str,
) -> ConfigFlowResult:
    """Submit a host to the form of a config flow and return the next step."""
    return await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_HOST: host},
    )


@pytest.mark.usefixtures("mock_setup_entry")
async def test_user_flow(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_device: MagicMock,
) -> None:
    """Test the user flow probes the controller and creates the entry."""
    result = await _async_start_user_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await _async_submit_host(hass, result, f" {HOST} ")

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == TITLE
    assert result["data"] == {CONF_HOST: HOST}
    assert result["options"] == {CONF_SCHEDULE: True}
    assert result["result"].unique_id == MAC
    mock_client.connect.assert_awaited_once()
    mock_device.fetch_metadata.assert_awaited_once()
    mock_client.close.assert_awaited_once()


@pytest.mark.usefixtures("mock_setup_entry")
@pytest.mark.parametrize(
    ("exception", "error"),
    [
        (NilanConnectionError("Connection refused."), "cannot_connect"),
        (NilanTimeoutError("Timed out."), "cannot_connect"),
    ],
)
async def test_user_flow_connection_errors(
    hass: HomeAssistant,
    mock_client: MagicMock,
    exception: Exception,
    error: str,
) -> None:
    """Test a failed connection shows an error and the flow can recover."""
    mock_client.connect.side_effect = exception
    result = await _async_start_user_flow(hass)

    result = await _async_submit_host(hass, result, HOST)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}
    assert suggested_value(result, CONF_HOST) == HOST
    mock_client.close.assert_awaited_once()

    mock_client.connect.side_effect = None
    result = await _async_submit_host(hass, result, HOST)

    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.usefixtures("mock_setup_entry")
@pytest.mark.parametrize(
    ("exception", "error"),
    [
        (NilanProtocolError("Unexpected transaction ID."), "not_cts700"),
        (ModbusExceptionResponse(3, 2), "not_cts700"),
        (InvalidRegisterValueError(1330, None, "No result returned."), "not_cts700"),
        (RuntimeError("Unexpected failure."), "unknown"),
    ],
)
async def test_user_flow_probe_errors(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_device: MagicMock,
    exception: Exception,
    error: str,
) -> None:
    """Test a device that does not answer like a CTS 700 shows an error."""
    mock_device.fetch_metadata.side_effect = exception
    result = await _async_start_user_flow(hass)

    result = await _async_submit_host(hass, result, HOST)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}
    mock_client.close.assert_awaited_once()

    mock_device.fetch_metadata.side_effect = None
    result = await _async_submit_host(hass, result, HOST)

    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.usefixtures("mock_setup_entry")
async def test_user_flow_rejects_zero_mac_address(
    hass: HomeAssistant,
    mock_device: MagicMock,
) -> None:
    """Test a device without a usable MAC address cannot be added."""
    mock_device.fetch_metadata.return_value = Metadata(
        mac_address="00:00:00:00:00:00",
        software_version="1.2.3",
    )
    result = await _async_start_user_flow(hass)

    result = await _async_submit_host(hass, result, HOST)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "not_cts700"}

    mock_device.fetch_metadata.return_value = METADATA
    result = await _async_submit_host(hass, result, HOST)

    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.usefixtures("mock_setup_entry")
async def test_user_flow_invalid_host(
    hass: HomeAssistant,
    mock_client: MagicMock,
) -> None:
    """Test a blank host is refused without probing."""
    result = await _async_start_user_flow(hass)

    result = await _async_submit_host(hass, result, "   ")

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_HOST: "invalid_host"}
    mock_client.connect.assert_not_awaited()

    result = await _async_submit_host(hass, result, HOST)

    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_duplicate_host_aborts(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Test a configured address aborts before connecting a second client."""
    mock_config_entry.add_to_hass(hass)
    result = await _async_start_user_flow(hass)

    result = await _async_submit_host(hass, result, HOST)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    mock_client.connect.assert_not_awaited()


@pytest.mark.parametrize(
    ("configured_host", "host"),
    [("nilan.example", "NILAN.example"), ("nilan.example", HOST)],
)
async def test_duplicate_host_name_or_address_aborts(
    hass: HomeAssistant,
    mock_client: MagicMock,
    configured_host: str,
    host: str,
) -> None:
    """Test a host name of a configured controller aborts before connecting."""
    MockConfigEntry(
        domain=DOMAIN,
        unique_id=MAC,
        data={CONF_HOST: configured_host},
        title=TITLE,
    ).add_to_hass(hass)
    addresses = {configured_host: frozenset({HOST}), HOST: frozenset({HOST})}
    result = await _async_start_user_flow(hass)

    with patch(
        "custom_components.nilan_cts700.config_flow.async_resolve_host",
        side_effect=lambda name: addresses.get(name, frozenset()),
    ):
        result = await _async_submit_host(hass, result, host)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    mock_client.connect.assert_not_awaited()


@pytest.mark.usefixtures("mock_setup_entry")
async def test_unresolvable_host_is_probed(
    hass: HomeAssistant,
    mock_client: MagicMock,
) -> None:
    """Test a host that does not resolve is still probed, as the probe reports it."""
    MockConfigEntry(
        domain=DOMAIN,
        unique_id=OTHER_MAC.lower(),
        data={CONF_HOST: OTHER_HOST},
        title="Other unit",
    ).add_to_hass(hass)
    result = await _async_start_user_flow(hass)

    with patch(
        "custom_components.nilan_cts700.config_flow.async_resolve_host",
        return_value=frozenset(),
    ):
        result = await _async_submit_host(hass, result, "nilan.invalid")

    assert result["type"] is FlowResultType.CREATE_ENTRY
    mock_client.connect.assert_awaited_once()


async def test_slow_probe_times_out_before_reconnect_delay(
    hass: HomeAssistant,
    mock_client: MagicMock,
) -> None:
    """Test a probe ends before a disconnected client may connect again."""
    assert PROBE_TIMEOUT < DEFAULT_RECONNECT_DELAY

    async def _slow_connect() -> None:
        await asyncio.sleep(1)

    mock_client.connect.side_effect = _slow_connect
    result = await _async_start_user_flow(hass)

    with patch("custom_components.nilan_cts700.device.PROBE_TIMEOUT", 0.01):
        result = await _async_submit_host(hass, result, HOST)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
    mock_client.close.assert_awaited_once()


async def test_duplicate_mac_aborts(
    hass: HomeAssistant,
    mock_client: MagicMock,
) -> None:
    """Test a configured controller at a new address aborts the user flow."""
    MockConfigEntry(
        domain=DOMAIN,
        unique_id=MAC,
        data={CONF_HOST: OTHER_HOST},
        title=TITLE,
    ).add_to_hass(hass)
    result = await _async_start_user_flow(hass)

    result = await _async_submit_host(hass, result, HOST)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    mock_client.close.assert_awaited_once()


async def test_reconfigure_flow(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_client_class: MagicMock,
    mock_client: MagicMock,
) -> None:
    """Test reconfigure frees the connection, probes the new address and reloads."""
    result = await init_integration.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    assert suggested_value(result, CONF_HOST) == HOST

    result = await _async_submit_host(hass, result, OTHER_HOST)
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert init_integration.data == {CONF_HOST: OTHER_HOST}
    assert hass.config_entries.async_entries(DOMAIN) == [init_integration]
    assert init_integration.state is ConfigEntryState.LOADED
    mock_client.disconnect.assert_awaited_once()
    assert mock_client_class.call_args.args == (OTHER_HOST,)


async def test_reconfigure_same_host_skips_probe(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Test reconfigure with the current address reloads without probing."""
    result = await init_integration.start_reconfigure_flow(hass)

    with patch("custom_components.nilan_cts700.config_flow.async_probe") as probe:
        result = await _async_submit_host(hass, result, HOST)
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert init_integration.data == {CONF_HOST: HOST}
    probe.assert_not_called()
    mock_client.disconnect.assert_not_awaited()


async def test_reconfigure_wrong_device(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_device: MagicMock,
) -> None:
    """Test reconfigure refuses an address where another unit answers."""
    mock_device.fetch_metadata.return_value = Metadata(
        mac_address=OTHER_MAC,
        software_version="1.2.3",
    )
    result = await init_integration.start_reconfigure_flow(hass)

    result = await _async_submit_host(hass, result, OTHER_HOST)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_device"
    assert init_integration.data == {CONF_HOST: HOST}


async def test_reconfigure_error_then_success(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Test reconfigure shows a probe error and can recover."""
    mock_client.connect.side_effect = NilanConnectionError("No route to host.")
    result = await init_integration.start_reconfigure_flow(hass)

    result = await _async_submit_host(hass, result, OTHER_HOST)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
    assert suggested_value(result, CONF_HOST) == OTHER_HOST

    mock_client.connect.side_effect = None
    result = await _async_submit_host(hass, result, OTHER_HOST)
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert init_integration.data == {CONF_HOST: OTHER_HOST}


async def test_reconfigure_invalid_host(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Test reconfigure refuses a blank host without probing."""
    result = await init_integration.start_reconfigure_flow(hass)

    result = await _async_submit_host(hass, result, "  ")

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_HOST: "invalid_host"}
    mock_client.disconnect.assert_not_awaited()


async def test_reconfigure_to_host_of_other_entry_aborts(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Test reconfigure never probes an address another entry is connected to."""
    MockConfigEntry(
        domain=DOMAIN,
        unique_id=OTHER_MAC.lower(),
        data={CONF_HOST: OTHER_HOST},
        title="Other unit",
    ).add_to_hass(hass)
    result = await init_integration.start_reconfigure_flow(hass)

    result = await _async_submit_host(hass, result, OTHER_HOST)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    mock_client.disconnect.assert_not_awaited()
    assert init_integration.data == {CONF_HOST: HOST}


async def test_reconfigure_entry_that_is_not_loaded(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Test reconfigure of an entry that is not loaded has no client to disconnect."""
    mock_config_entry.add_to_hass(hass)
    result = await mock_config_entry.start_reconfigure_flow(hass)

    result = await _async_submit_host(hass, result, OTHER_HOST)
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert mock_config_entry.data == {CONF_HOST: OTHER_HOST}
    mock_client.disconnect.assert_not_awaited()


async def test_options_flow_reloads_entry(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Test the options flow changes the schedule option and reloads the entry."""
    coordinator = get_coordinator(init_integration)
    assert coordinator.schedule_enabled is False

    result = await hass.config_entries.options.async_init(init_integration.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"
    assert suggested_value(result, CONF_SCHEDULE) is False

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_SCHEDULE: True},
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert init_integration.options == {CONF_SCHEDULE: True}
    assert init_integration.state is ConfigEntryState.LOADED
    assert get_coordinator(init_integration) is not coordinator
    assert get_coordinator(init_integration).schedule_enabled is True
    mock_client.close.assert_awaited_once()
