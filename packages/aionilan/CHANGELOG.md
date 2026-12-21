# Changelog

All notable changes to `aionilan` are documented in this file. The format is based
on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - Unreleased

Initial release: an asyncio port of the protocol layer of the Homebridge plugin
homebridge-nilan 2.0.0-beta.4.

### Added

- `ModbusTcpClient`, a dependency-free Modbus TCP client for function codes 3 and 6:
  one socket, one request in flight under a FIFO lock, a 5-second timeout, and a
  lazy 10-second reconnect delay after timeouts, socket errors and malformed
  responses. Modbus exception responses and write-echo mismatches keep the
  connection. Transaction identifiers stay within 0 to 255, as in the plugin.
- `ModbusTransport`, the protocol that `CTS700` uses, with the same method
  signatures as `modbus_connection.ModbusUnit`.
- `aionilan.cts700.CTS700` for the CTS 700 2015 register map: metadata, readings,
  settings and week program reads in the plugin's request order, and explicit
  setters for fan speed, room and hot-water setpoints, ventilation mode, the
  ventilation and hot-water pause bits, and the filter resets.
- Optional handling of the registers first read in plugin 2.0 (inlet fan output,
  system working mode, filter counters): a rejected or out-of-range value yields
  `None`, while connection errors still fail the read.
- Single-bit, lock-serialized read-modify-write of the shared pause register.
- `TargetResolver` with a versioned, JSON-serializable snapshot that tracks room
  and hot-water overrides of the week schedule and restores them for 15 minutes.
  Schedule records accept hot-water targets up to 65 °C, as the panel allows in a
  week program (60 °C before plugin 2.0.0-beta.4), and `create_snapshot` returns
  `None` for a snapshot that `restore_snapshot` would reject.
- `js_round`, the `Math.round`-compatible rounding used for setpoints.
- An exception hierarchy under `NilanError` with short readable messages.
