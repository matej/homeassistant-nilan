<p align="left">
  <a href="https://www.home-assistant.io"><img src="https://brands.home-assistant.io/homeassistant/icon.png" height="70" alt="Home Assistant logo"></a>
  &nbsp;
  <a href="https://www.nilan.dk"><img src="https://github.com/matej/homeassistant-nilan/raw/main/docs/images/nilan-logo.png" height="70" alt="Nilan logo"></a>
</p>

# Nilan CTS 700 for Home Assistant

A Home Assistant custom integration for [Nilan](https://www.nilan.dk) Compact P ventilation and
hot-water units with the older, non-touchscreen CTS 700 controller. It talks to the controller
directly over Modbus TCP on your local network; no cloud service is involved. It is a port of the
Homebridge plugin [homebridge-nilan](https://github.com/matej/homebridge-nilan) 2.0 and keeps its
behaviour.

[![CI](https://github.com/matej/homeassistant-nilan/actions/workflows/ci.yml/badge.svg)](https://github.com/matej/homeassistant-nilan/actions/workflows/ci.yml)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz)
[![PyPI](https://img.shields.io/pypi/v/aionilan.svg)](https://pypi.org/project/aionilan/)

> **Status: beta 0.1.0b1, first tests on hardware.** On one Compact P, reading all values and
> changing the room temperature, the fan speed and the ventilation pause work. The hot-water
> controls, the Heat and Cool modes, the filter resets and Apple Home have only been tested against
> simulated responses. If you try it, please report what works and what does not in an
> [issue](https://github.com/matej/homeassistant-nilan/issues).

## Compatibility

| Component | Supported versions |
| --- | --- |
| Nilan controller | Compact P with the older, non-touchscreen CTS 700 panel |
| Home Assistant | 2026.11.0 or newer |
| Connection | Modbus TCP, port 502, unit ID 1 |
| Modbus clients | One at a time |

The newer CTS 700 touchscreen panel uses a different protocol and is **not supported**; neither is
the CTS 602 controller. The integration implements the register map described in
[docs/register-map.md](https://github.com/matej/homeassistant-nilan/blob/main/docs/register-map.md).

<img src="https://github.com/matej/homeassistant-nilan/raw/main/docs/images/nilan-compact-p.png" height="200" alt="Nilan Compact P"> <img src="https://github.com/matej/homeassistant-nilan/raw/main/docs/images/nilan-cts-700.jpg" height="200" alt="Nilan CTS 700 control panel">

> **Only one Modbus client can be connected to the controller at a time.** If you use the
> Homebridge plugin, stop Homebridge or remove the plugin before you add this integration, and do
> not run both. The same applies to any other Modbus tool. See
> [Migrating from homebridge-nilan](https://github.com/matej/homeassistant-nilan/blob/main/docs/migrating-from-homebridge.md).

## What you get

Each controller becomes one device, named **Nilan Compact P** (manufacturer Nilan, model Compact P,
model ID CTS 700), with the controller's firmware version and MAC address. You can rename the
device; the entity IDs below are the defaults for that name.

| Entity | Default entity ID | Description |
| --- | --- | --- |
| Climate | `climate.nilan_compact_p` | Ventilation mode and room temperature: Off (ventilation paused), Heat, Cool and Heat/Cool (automatic). Current room temperature and humidity; target 5 to 50 °C in 0.5 °C steps. |
| Fan "Ventilation" | `fan.nilan_compact_p_ventilation` | Ventilation on and off (pause) and fan speed in 1 % steps. Shows the effective fan output. |
| Water heater "Hot water" | `water_heater.nilan_compact_p_hot_water` | Hot-water production: Heat pump (running) or Off (paused). Target 10 to 65 °C in 1 °C steps; the current temperature is the top of the tank. |
| Sensor "Room temperature" | `sensor.nilan_compact_p_room_temperature` | The temperature the controller regulates on. |
| Sensor "Outdoor temperature" | `sensor.nilan_compact_p_outdoor_temperature` | |
| Sensor "Panel temperature" | `sensor.nilan_compact_p_panel_temperature` | Temperature at the CTS 700 panel. |
| Sensor "Hot water temperature" | `sensor.nilan_compact_p_hot_water_temperature` | Top of the hot-water tank (T11). |
| Sensor "Humidity" | `sensor.nilan_compact_p_humidity` | Relative humidity. |
| Sensor "Operation mode" | `sensor.nilan_compact_p_operation_mode` | What the unit does now: Undefined, Cooling, Heating, Ventilation or Hot water. |

Diagnostic and configuration entities are listed on the device page and are not added to
dashboards or to the HomeKit Bridge automatically:

| Entity | Default entity ID | Enabled by default | Description |
| --- | --- | --- | --- |
| Sensor "Working mode" | `sensor.nilan_compact_p_working_mode` | yes | Idle, Auto, Extended operation, Manual, LON or Service. |
| Sensor "Fan speed setpoint" | `sensor.nilan_compact_p_fan_speed_setpoint` | yes | The user fan-speed target. |
| Sensor "Inlet fan output" | `sensor.nilan_compact_p_inlet_fan_output` | no | The raw inlet fan output; unlike the fan, not shown as 0 while ventilation is paused. |
| Sensors "Inlet filter life" and "Outlet filter life" | `sensor.nilan_compact_p_inlet_filter_life`, `sensor.nilan_compact_p_outlet_filter_life` | yes | Share of the replacement interval left, in percent. |
| Sensors "Inlet filter days remaining" and "Outlet filter days remaining" | `sensor.nilan_compact_p_inlet_filter_days_remaining`, `sensor.nilan_compact_p_outlet_filter_days_remaining` | yes | Days until the filter is due; 0 means change it. |
| Sensors "Room target source" and "Hot water target source" | `sensor.nilan_compact_p_room_target_source`, `sensor.nilan_compact_p_hot_water_target_source` | no | Schedule or User: where the displayed temperature target comes from. |
| Buttons "Reset inlet filter" and "Reset outlet filter" | `button.nilan_compact_p_reset_inlet_filter`, `button.nilan_compact_p_reset_outlet_filter` | yes | Restart the filter's day counter after you replace the filter. |

## Hardware setup

Use the built-in network connection to connect the Compact P to your home network. Its default IP
address is `192.168.5.107`. The machine running Home Assistant must be able to reach that address
on TCP port 502.

### Adjust the Device IP

Adjust the Compact P network settings through the CTS 700 control panel. Switch to Super User mode
under `Settings > Change user level`, then update the IP address, network mask, and gateway under
`Settings > Network settings`. Reserve the address in your router or choose one outside its DHCP
pool to avoid address conflicts.

### Add Second Subnet (Advanced)

Alternatively, route your existing network to the Compact P's `192.168.5.0/24` subnet. This lets
you keep the controller's default address.

The exact configuration depends on your router. For example, with a MikroTik router, where
`198.51.100.0/24` stands for your existing LAN:

```text
ip address add interface=bridge1 address=192.168.5.1/24
ip firewall filter add chain=forward src-address=198.51.100.0/24 dst-address=192.168.5.0/24 action=accept
ip firewall filter add chain=forward src-address=192.168.5.0/24 dst-address=198.51.100.0/24 action=accept
```

Only change routing and firewall rules if you understand their effect on your network.

## Installation

<!-- ha-marketplace:exclude-start -->
### Install as a custom repository

The integration is installed as a custom repository. On Home Assistant 2026.11 and newer, HACS is
built into Home Assistant as the **Marketplace**, which uses the same catalog and `hacs.json`, and
the separate HACS integration can no longer be installed.

1. Go to **Settings** > **Marketplace**.
2. In the upper-right corner, select **Add from link**.
3. Under **GitHub link**, enter `matej/homeassistant-nilan` and select **Add**. If you have not
   connected a GitHub account to the Marketplace yet, it asks you to; adding a repository from a
   link needs that connection. If you are asked for the type, select **Integration**.
4. Open **Nilan CTS 700** in the list, select **Install**, check the version, and select
   **Install** again.
5. When the installation is complete, the setup of the integration opens; see
   [Add the integration](#add-the-integration).

While only beta versions exist, turn on the repository's **Pre-release** switch to get them.

New versions appear under **Settings** > **Updates**. For a repository added from a link, the
Marketplace checks GitHub for new versions every 48 hours, as long as GitHub is connected.

### Manual installation

Copy the `custom_components/nilan_cts700` folder of the newest
[release](https://github.com/matej/homeassistant-nilan/releases) into the
`custom_components` folder of your Home Assistant configuration and restart Home Assistant. You
then have to install updates the same way.
<!-- ha-marketplace:exclude-end -->

### Add the integration

1. Make sure that no other Modbus client, such as Homebridge with the Nilan plugin, is connected
   to the controller.
2. Go to **Settings** > **Devices & services**, select **Add integration**, and search for
   **Nilan CTS 700**. Skip this step if the setup already opened after the installation.
3. Enter the address of the controller (see [Configuration](#configuration)).

Home Assistant installs the [`aionilan`](https://pypi.org/project/aionilan/) library from PyPI
automatically.

### Remove the integration

1. Go to **Settings** > **Devices & services** > **Nilan CTS 700**, open the three-dot menu of
   each entry, and select **Delete**. This removes the device, its entities and the saved override
   state. When you delete the last entry of an integration installed from the Marketplace, Home
   Assistant asks whether to uninstall it too.
2. If you did not uninstall it there, open the repository in **Settings** > **Marketplace**, open
   the three-dot menu, and select **Uninstall**. Restart Home Assistant when a repair asks you to.
   After a manual installation, delete the `custom_components/nilan_cts700` folder and restart
   instead.

## Configuration

The setup asks for one value:

| Field | Description |
| --- | --- |
| Host | IP address or hostname of the controller. The factory default is 192.168.5.107. On the panel, see Settings > Network settings in Super user mode. |

Port 502 and unit ID 1 are fixed. During setup the integration connects once, reads the
controller's MAC address and firmware version, and disconnects. The MAC address identifies the
unit, so the same controller cannot be added twice, neither under the same address nor under a
different one. Because the controller accepts only one connection, setup does not connect to an
address that a configured controller already uses, including a host name that resolves to it. The
setup connection gives up after 8 seconds. For several units, add the integration once per
controller.

### Change the controller address

When the controller gets a new address, go to **Settings** > **Devices & services** >
**Nilan CTS 700**, open the three-dot menu of the entry, and select **Reconfigure**. Enter the new
address. The integration first releases its own connection, then checks that the controller at the
new address is the same unit, with the same MAC address. The device, its entities and their
history stay. A different unit is refused; add it as a new device instead.

If a different unit answers at the configured address when Home Assistant starts, the entry shows
an error and does not load. Reconfigure it with the correct address.

### Options

Select **Configure** on the entry under **Settings** > **Devices & services** > **Nilan CTS 700**.

| Option | Default | Description |
| --- | --- | --- |
| Read week schedule | On | Enable this when a week schedule is programmed on the controller. Scheduled temperature targets and temporary overrides are shown without ever writing schedule values to the controller. Turn it off if no week program is configured. |

Changing the option reloads the integration.

## Ventilation, climate and hot water

- The controller's pause register holds two independent switches: one for ventilation and one for
  hot water. Turning the climate entity or the fan off pauses ventilation; turning the water heater
  off pauses hot-water production. Every change flips only its own switch, so pausing ventilation
  never resumes hot water, or the other way round. The climate entity and the fan share the
  ventilation switch: turning one off turns the other off as well.
- Climate modes: Off pauses ventilation and leaves the mode setting alone. Heat and Cool force
  heating or cooling, and Heat/Cool lets the controller choose. Selecting one of these three resumes
  ventilation and then sets the mode; if resuming fails, the mode is not changed. Turning the
  climate entity on only resumes ventilation and keeps the mode.
- The climate action is Heating or Cooling when the controller heats or cools, Idle in ventilation,
  hot-water and undefined operation modes, and Off while ventilation is paused.
- The water heater has two operation modes: Heat pump while hot-water production runs and Off while
  it is paused. Selecting one is the same as turning the water heater on or off.

## Week schedule

Enable **Read week schedule** when a week program is active on the controller. The integration
reads the active entry and never writes its values back to the user registers. The CTS 700 keeps
scheduled and user temperature targets separately: a change from Home Assistant, the control panel
or another Modbus client temporarily overrides the active schedule without leaving automatic
working mode, and the next schedule entry resumes control. The integration tracks those changes
independently for room and hot-water targets. Turn the option off if no week program is configured.

The week program is read only while the controller's working mode is Auto, and at most once per
controller minute. In other working modes, or with the option off, the climate and water heater
entities show the user targets. If the controller does not report its working mode, they also
show the user targets, and the integration logs a warning once. A known override is kept while the
working mode is unavailable, and it is shown again as soon as the controller reports Auto.

While a known room or hot-water override is active, the integration saves it in Home Assistant's
storage: when it changes, every 5 minutes while it lasts, and when Home Assistant or the
integration stops. After a restart it restores that state only when the controller time advanced
by no more than 15 minutes and the complete active schedule entry and the user targets are
unchanged. Expired, malformed, or ambiguous state is discarded in favour of the active schedule.

Known limitation: the integration polls every 10 seconds, so it cannot always tell whether a
temperature change made within a few seconds of a schedule transition came before or after it. In
that case Home Assistant may show the new schedule value instead of the override until the next
schedule entry or the next change.

The sensors Room target source and Hot water target source (disabled by default) show whether the
displayed targets come from the schedule or from an override.

## Fan behaviour

The fan reports the controller's effective inlet fan output rather than attempting to infer
whether the schedule or the user target selected it. Consequently, humidity control, cooling,
balancing, and other automatic functions can move the displayed speed away from the value you set.
Setting a speed writes the user target once; a different read-back value never causes a retry.
Turning the fan off uses the CTS 700 ventilation pause and keeps the configured user target. The
controller accepts running targets from 20 % through 100 %; requests from 1 % through 19 % are
raised to 20 %, while 0 % pauses ventilation. Setting a speed while ventilation is paused resumes
ventilation first. After a pause the unit can take several minutes to start the fan again; until
then the fan is on without a speed. If the controller does not report its inlet fan output, the fan
shows the user target instead and the integration logs a warning once. The Fan speed setpoint
sensor always shows the user target.

## Filters

The CTS 700 tracks each filter by time: a replacement interval of 30 to 360 days and the days
elapsed since the last reset, separately for the inlet and the outlet filter. For each filter the
integration shows the life left in percent and the days remaining; 0 days remaining means the
filter is due. After you replace a filter, press its reset button to restart the counter.

If the controller rejects the filter counters or reports values outside this time-based range, the
filter sensors show unknown, the other entities keep updating, and the integration logs a warning
once.

To get a notification when a filter is due, add an automation like this one:

```yaml
alias: "Nilan filter change due"
triggers:
  - trigger: numeric_state
    entity_id:
      - sensor.nilan_compact_p_inlet_filter_days_remaining
      - sensor.nilan_compact_p_outlet_filter_days_remaining
    below: 1
actions:
  - action: persistent_notification.create
    data:
      title: "Nilan Compact P"
      message: >-
        {{ state_attr(trigger.entity_id, 'friendly_name') }} is 0. Replace the filter,
        then press its reset button.
```

## Apple Home

The integration has no HomeKit support of its own; use Home Assistant's HomeKit Bridge. With the
climate, fan, water heater and sensor domains included, Apple Home is expected to show a
thermostat with Off, Heat, Cool and Auto and the humidity, a fan with 1 % speed steps whose Off
pauses ventilation, a second thermostat for hot water limited to Heat and Off, and temperature and
humidity sensors. Unlike the plugin, each entity is a separate accessory, and the filter entities
are not bridged. See
[Apple Home through the HomeKit Bridge](https://github.com/matej/homeassistant-nilan/blob/main/docs/homekit-bridge.md)
for the setup, how to bridge the same accessories as the plugin, and which parts are verified.

## Data updates

The integration polls the controller every 10 seconds. One poll sends 18 read requests, in the
same order as the Homebridge plugin: 11 for readings and 7 for settings. With **Read week
schedule** on and the controller in Auto working mode, it also reads the week program, in 1 to 3
requests, at most once per controller minute. After you change something, the new value shows at
once, and the integration polls again about 2 seconds later. When a poll fails, the entities are
unavailable until the next successful poll.

## Known limitations

- Version 0.1.0b1 has been tested on one unit only, and not with every control; see the status note
  at the top.
- Only one Modbus client can be connected to the controller at a time.
- The controller is not discovered; enter its address yourself.
- Only the older, non-touchscreen CTS 700 is supported.
- Week programs are read, never written, and year programs are not read.
- The bottom hot-water tank temperature (T12) is not read.
- Temperature changes within a few seconds of a schedule transition can be misattributed; see
  [Week schedule](#week-schedule).

## Troubleshooting

- **Failed to connect**: check that the Home Assistant host can reach the controller's address on
  TCP port 502, and that no other Modbus client is connected. Stop Homebridge or remove the Nilan
  plugin; the controller accepts only one client.
- **The device answered, but not like a CTS 700 controller**: the address belongs to another
  device, or the panel is not the older, non-touchscreen CTS 700.
- **Entities are unavailable**: polls are failing. The log has one error for the outage and one
  message when updates resume. After a timeout or a dropped connection, the integration waits
  10 seconds before it reconnects, so recovery takes up to two polls.
- **Warnings in the log**: "Filter counters are unavailable or outside the supported time-based
  range", "Inlet fan output is unavailable; reporting the user fan-speed target instead" and
  "System working mode is unavailable; reporting user temperature targets instead of the week
  schedule" mean that the controller rejected an optional register or reported a value outside its
  range. Each is logged once, with a message when the value is back.
- **Diagnostics**: on **Settings** > **Devices & services** > **Nilan CTS 700**, open the three-dot
  menu of the entry and select **Download diagnostics**. The host and MAC address are redacted;
  check the file before you attach it to an issue.
- **Debug logging**: on the same page, select **Enable debug logging** in the three-dot menu,
  reproduce the problem, and select **Disable debug logging** to download the log. This covers the
  integration and the `aionilan` library. In YAML:

  ```yaml
  logger:
    default: warning
    logs:
      custom_components.nilan_cts700: debug
      aionilan: debug
  ```

## The aionilan library

The Modbus client and the CTS 700 register map live in
[`aionilan`](https://github.com/matej/homeassistant-nilan/tree/main/packages/aionilan), a
dependency-free asyncio library in `packages/aionilan` that is published on
[PyPI](https://pypi.org/project/aionilan/). Home Assistant installs it with the integration. It
does not depend on Home Assistant and can be used on its own.

## Contributing and security

See [CONTRIBUTING.md](https://github.com/matej/homeassistant-nilan/blob/main/CONTRIBUTING.md) for
development and pull request guidance and
[AGENTS.md](https://github.com/matej/homeassistant-nilan/blob/main/AGENTS.md) for the architecture
and protocol invariants. Report security-sensitive issues according to
[SECURITY.md](https://github.com/matej/homeassistant-nilan/blob/main/SECURITY.md), not in a public
issue.

## Disclaimer

The integration is based on the open Nilan Modbus protocol and only accesses user-level registers
without needing any privileged access. The Homebridge plugin it is ported from was extensively
tested on the author's own hardware, but this integration has only been tested briefly on it, and
there are no guarantees that it will perform without issues in your environment. Please proceed at
your own risk.

This integration and its author are not associated with Nilan A/S.

Nilan is a registered trademark of [Nilan A/S](https://www.nilan.dk). The Nilan logo in
`custom_components/nilan_cts700/brand` is used only to identify the supported hardware.
