# Changelog

All notable changes to the Nilan CTS 700 integration (`nilan_cts700`) are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Changes to the
`aionilan` library are listed in [packages/aionilan/CHANGELOG.md](packages/aionilan/CHANGELOG.md).

## 0.1.0 - Unreleased

Initial release: port of homebridge-nilan 2.0 (2.0.0-beta.4) to Home Assistant. Reading all
values and changing the room temperature, the fan speed and the ventilation pause were tested on one
Compact P; the other controls and Apple Home were tested with simulated responses only.

### Added

- Config flow that connects to the controller once, reads its MAC address and firmware version,
  and uses the MAC address as the identity of the unit. The same controller cannot be added twice.
- Reconfigure flow to change the controller address while keeping the device, its entities and
  their history.
- Option **Read week schedule** (on by default), changeable without removing the integration.
- Climate entity with the modes Off (ventilation paused), Heat, Cool and Heat/Cool, the current
  room temperature and humidity, a room target of 5 to 50 °C in 0.5 °C steps, and the heating or
  cooling action.
- Fan entity "Ventilation" with on and off (ventilation pause) and the speed in 1 % steps,
  reporting the effective inlet fan output with the user target as fallback.
- Water heater entity "Hot water" with the modes Heat pump and Off (hot-water pause) and a target of
  10 to 65 °C in 1 °C steps.
- Sensors for room, outdoor, panel and hot-water temperature, humidity and operation mode, and
  diagnostic sensors for the working mode, fan speed setpoint, inlet fan output, filter life,
  filter days remaining and the source of the displayed temperature targets.
- Buttons to reset the inlet and outlet filter counters.
- Read-only week-schedule support with independent room and hot-water override tracking. Active
  overrides are saved in Home Assistant's storage and restored after a restart within 15 minutes
  of controller time.
- Polling every 10 seconds in the plugin's request order, an immediate update after a change
  followed by a refresh about 2 seconds later, and once-per-outage logging of failed polls.
- Log-once warnings, with recovery messages, when the filter counters, the inlet fan output or the
  working mode are unavailable. A poll that cannot read the working mode shows the user targets but
  keeps known overrides and their saved state.
- Setup and reconfigure refuse an address another entry uses, compared without case and by the
  addresses a host name resolves to, and stop probing after 8 seconds, before the running client
  may reconnect.
- Diagnostics download with the host and MAC address redacted.
- English translations, entity icons and a brand icon.
- Documentation for the HomeKit Bridge, the register map and migrating from homebridge-nilan.
- Uses the new `aionilan` 0.1.0 library, a dependency-free asyncio Modbus TCP client for the
  CTS 700.

### Changed

Compared with homebridge-nilan 2.0:

- The unit is identified by its MAC address instead of its IP address.
- Setting a fan speed while ventilation is paused resumes ventilation first, so the HomeKit Bridge
  can start the fan from Apple Home.
- While the unit restarts the fan after a pause, the fan is on without a speed instead of at 0 %,
  because the HomeKit Bridge would store that as 1 %.
- Each function is a separate Home Assistant entity. Apple Home access goes through Home
  Assistant's HomeKit Bridge, which creates one accessory per entity.
- In ventilation, hot-water and undefined operation modes the climate action is Idle, where the
  plugin showed Off.
- Filter maintenance is shown as sensors and reset buttons instead of HomeKit filter maintenance
  services.
