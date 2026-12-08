"""Construction of the Modbus client and the CTS 700 device.

This module is the only place that creates them, so tests can replace both here.
"""

from aionilan import (
    DEFAULT_PORT,
    DEFAULT_RECONNECT_DELAY,
    DEFAULT_TIMEOUT,
    DEFAULT_UNIT_ID,
    ModbusTcpClient,
)
from aionilan.cts700 import CTS700, Metadata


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
    unchanged.
    """
    client, device = create_device(host)
    try:
        await client.connect()
        return await device.fetch_metadata()
    finally:
        await client.close()
