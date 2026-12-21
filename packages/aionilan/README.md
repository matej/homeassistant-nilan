# aionilan

Asynchronous Python client for [Nilan](https://www.nilan.dk) Compact P ventilation
units with the older, non-touchscreen CTS 700 controller.

- Talks to the controller directly over **Modbus TCP** (port 502, unit ID 1); no cloud.
- Implements the **CTS 700 2015 register map** (holding registers, function codes 3
  and 6), following Nilan's *CTS 700 Modbus Registers Description*, revision 2.01.
- Uses **one TCP connection** with one request in flight, because the controller
  accepts a single Modbus client.
- Pure `asyncio`, fully typed, and **no runtime dependencies**.

It is a port of the protocol layer of the Homebridge plugin
[homebridge-nilan](https://github.com/matej/homebridge-nilan) 2.0.0-beta.4, and it
powers the [Nilan CTS 700 integration for Home Assistant](https://github.com/matej/homeassistant-nilan).
Version 0.1.0b1 has been tested briefly on one unit; please report what you find.

The newer CTS 700 touchscreen panel and the CTS 602 use different register maps and
are not supported.

## Installation

Python 3.13 or newer is required.

```sh
pip install --pre aionilan  # only beta versions exist so far
```

## Usage

```python
import asyncio

from aionilan import ModbusTcpClient, NilanError
from aionilan.cts700 import CTS700


async def main() -> None:
    client = ModbusTcpClient("192.0.2.1")  # port 502, unit ID 1, 5 s timeout
    device = CTS700(client)
    try:
        await client.connect()
        metadata = await device.fetch_metadata()
        readings = await device.fetch_readings()
        settings = await device.fetch_settings()
        print(metadata.mac_address, metadata.software_version)
        print(readings.room_temperature, readings.humidity, readings.inlet_fan_output)
        print(settings.fan_speed, settings.ventilation_paused, settings.pause)

        # Writes happen only when you call a setter.
        await device.set_room_temperature_setpoint(21.5)
    except NilanError as err:
        print(f"Controller error: {err}")
    finally:
        await client.close()


asyncio.run(main())
```

Temperatures are degrees Celsius as `float`; percentages are `int`. Registers that
the plugin only started reading in version 2.0 (inlet fan output, system working
mode and the filter counters) are optional: if the controller rejects them or
reports an out-of-range value, the field is `None` instead of failing the read.

## API overview

`aionilan` holds the transport and the exceptions:

| Name | Purpose |
| --- | --- |
| `ModbusTcpClient(host, *, port, unit_id, timeout, reconnect_delay)` | Modbus TCP client. `connect()`, `disconnect()`, `close()`, `read_holding_registers()`, `write_register()`, and the `connected` and `closed` properties. |
| `ModbusTransport` | Protocol that `CTS700` needs; implement it to use another Modbus stack. |
| `NilanError` | Base class of every exception. `str(err)` is a short readable reason. |
| `NilanConnectionError` | No usable connection; `NilanTimeoutError` and `NilanProtocolError` are subclasses. |
| `ModbusExceptionResponse` | The controller answered with a Modbus exception; the connection stays open. |
| `NilanWriteError` | The controller echoed a different value for a write. |
| `InvalidRegisterValueError` | A required register held a value outside its documented range. |
| `NilanValueError` | An argument was out of range; raised before any I/O. |

`aionilan.cts700` holds the CTS 700 register map:

| Name | Purpose |
| --- | --- |
| `CTS700(transport)` | `fetch_metadata()`, `fetch_readings()`, `fetch_settings()`, `fetch_week_program()`, `fetch_active_week_program(now)`, and the setters below. |
| `Metadata`, `Readings`, `Settings`, `ControllerDateTime`, `WeekScheduleRecord`, `FilterStatus` | Frozen dataclasses returned by the reads. |
| `PauseOption`, `VentilationMode`, `OperationMode`, `SystemWorkingMode` | Register enums. |
| `TargetResolver`, `UserTargets`, `ResolvedTargets`, `TargetKind`, `TargetSource` | Decide whether the displayed room and hot-water targets come from the week schedule or from a user override, with a versioned, JSON-serializable snapshot for persistence. |
| `Register` and the `*_MIN` / `*_MAX` constants | Register addresses and the accepted setpoint ranges. |
| `js_round` | The rounding used for setpoints, identical to JavaScript `Math.round`. |

The setters are `set_fan_speed()` (20 to 100 %, rounded down),
`set_room_temperature_setpoint()` (5 to 50 C), `set_dhw_temperature_setpoint()`
(10 to 65 C), `set_ventilation_mode()`, `set_ventilation_paused()`,
`set_dhw_paused()`, `reset_inlet_filter()` and `reset_outlet_filter()`.

## Safety notes

- **Writes are explicit.** Reads never write to the controller, and the week
  schedule is only read, never copied into the user registers. A register is
  written only when your code calls one of the setters above, and each setter
  writes once without retrying.
- **The pause register is shared.** Register 4727 pauses ventilation (bit 0) and hot
  water (bit 1). `set_ventilation_paused()` and `set_dhw_paused()` change one bit
  with a read-modify-write that a lock in the `CTS700` instance serializes, so two
  concurrent changes never lose a bit. There is deliberately no method that writes
  the whole register. Use a single `CTS700` instance per controller.
- **One connection at a time.** The CTS 700 accepts one Modbus TCP client, so stop
  any other client (for example the Homebridge plugin or a Modbus tool) first, and
  use one `ModbusTcpClient` per controller. The client serializes all requests on
  one socket. After a timeout or socket error it drops the socket, fails requests
  fast for 10 seconds, and then reconnects on the next request.

## License

Apache License 2.0. Nilan is a registered trademark of Nilan A/S. This project is
not associated with Nilan A/S.
