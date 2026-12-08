"""Construction of the Modbus client and the CTS 700 device.

This module is the only place that creates them, so tests can replace both here.
"""

import asyncio
import socket
from typing import Final

from aionilan import (
    DEFAULT_PORT,
    DEFAULT_RECONNECT_DELAY,
    DEFAULT_TIMEOUT,
    DEFAULT_UNIT_ID,
    ModbusTcpClient,
    NilanTimeoutError,
)
from aionilan.cts700 import CTS700, Metadata

# A probe must end before a disconnected client may reconnect: reconfigure frees the
# controller's single connection, and the running client waits the reconnect delay
# before it connects again. Connecting and two reads could otherwise take 15 s.
PROBE_TIMEOUT: Final = DEFAULT_RECONNECT_DELAY - 2.0  # seconds


def create_device(host: str) -> tuple[ModbusTcpClient, CTS700]:
    """Build an unconnected client and the CTS 700 device that uses it.

    The client uses TCP port 502, unit ID 1, a 5 s timeout and a 10 s reconnect delay.
    """
    client = ModbusTcpClient(
        host,
        port=DEFAULT_PORT,
        unit_id=DEFAULT_UNIT_ID,
        timeout=DEFAULT_TIMEOUT,
        reconnect_delay=DEFAULT_RECONNECT_DELAY,
    )
    return client, CTS700(client)


async def async_probe(host: str) -> Metadata:
    """Connect to the controller at `host`, read its metadata and disconnect.

    The connection is closed before returning or raising. Library errors are raised
    unchanged; a probe that takes longer than PROBE_TIMEOUT in all raises
    NilanTimeoutError.
    """
    client, device = create_device(host)
    timeout = asyncio.timeout(PROBE_TIMEOUT)
    try:
        async with timeout:
            await client.connect()
            return await device.fetch_metadata()
    except TimeoutError as err:
        if not timeout.expired():
            raise
        raise NilanTimeoutError("The controller did not answer in time.") from err
    finally:
        await client.close()


async def async_resolve_host(host: str) -> frozenset[str]:
    """Return the IP addresses `host` resolves to, or an empty set if it fails.

    Only the name is resolved; nothing connects to the controller.
    """
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            host, DEFAULT_PORT, type=socket.SOCK_STREAM
        )
    except OSError:
        return frozenset()
    return frozenset(str(info[4][0]) for info in infos)
