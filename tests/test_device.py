"""Tests for the construction and probing helpers of the device module."""

import socket
from typing import TYPE_CHECKING
from unittest.mock import patch

from custom_components.nilan_cts700.device import async_resolve_host

from . import HOST

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


async def test_resolve_ip_address(hass: HomeAssistant) -> None:
    """Test an IP address resolves to itself without a lookup."""
    assert await async_resolve_host(HOST) == frozenset({HOST})


async def test_resolve_failure_returns_no_addresses(hass: HomeAssistant) -> None:
    """Test a name that does not resolve gives an empty set, not an error."""
    with patch.object(hass.loop, "getaddrinfo", side_effect=socket.gaierror):
        assert await async_resolve_host("nilan.invalid") == frozenset()
