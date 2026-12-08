# Migrating from homebridge-nilan

This guide is for users of the Homebridge plugin
[homebridge-nilan](https://github.com/matej/homebridge-nilan) who switch to this integration. The
integration is a port of plugin 2.0: it reads and writes the same registers in the same order,
polls every 10 seconds, and uses the same week-schedule and override logic.

## 1. Stop the plugin first

The CTS 700 accepts only one Modbus TCP client at a time. While Homebridge is connected to the
controller, the integration cannot connect, and its setup fails with "Failed to connect". Before
you add the integration, do one of the following:

- In Homebridge UI, open **Plugins**, then disable or uninstall **Homebridge Nilan**, and restart
  Homebridge.
- Remove the `Nilan` platform entry from Homebridge's `config.json` and restart Homebridge. Other
  plugins keep working.
- Stop Homebridge, if it runs nothing else.

Do not run the plugin and the integration against the same controller at the same time. The same
applies to any other Modbus tool.

Before you switch, note down what you set up for the plugin's accessory in Apple Home: its room,
names, scenes, automations and favourites. None of it carries over.

## 2. Install the integration

Install and set up the integration as described in the [README](../README.md#installation), with
the same address you used as `host` in the plugin.

## 3. Settings

| Plugin setting | Integration |
| --- | --- |
| `devices[].host` | **Host** during setup. Change it later with **Reconfigure**. |
| `devices[].schedule` | The option **Read week schedule**. It is on by default, as in the plugin. |
| `devices[].name` | The device name, "Nilan Compact P" by default. Rename the device in Home Assistant. |
| Several entries in `devices` | Add the integration once per controller. |

The plugin derived the accessory's identity from the IP address, so changing `host` created a new
accessory. The integration identifies the unit by its MAC address: when the controller gets a new
address, use **Reconfigure**, and the device, its entities and their history stay.

The plugin kept its temperature-override checkpoint in Homebridge's accessory cache. It is not
migrated. With **Read week schedule** on, the climate and water heater entities therefore show the
active schedule's targets after the switch, until a temperature is changed again or the next
schedule entry starts.

## 4. From plugin services to entities

| Plugin service | Home Assistant entity |
| --- | --- |
| Thermostat "Temperature": room temperature and target, humidity, Off/Heat/Cool/Auto | `climate.nilan_compact_p`: modes Off, Heat, Cool and Heat/Cool |
| Fan "Ventilation Fan": active, rotation speed | `fan.nilan_compact_p_ventilation` |
| Thermostat "Hot Water": Off/Heat, target 10 to 65 °C | `water_heater.nilan_compact_p_hot_water`: Heat pump or Off |
| Temperature sensor "Outside" | `sensor.nilan_compact_p_outdoor_temperature` |
| Temperature sensor "Panel" | `sensor.nilan_compact_p_panel_temperature` |
| Filter maintenance "Inlet Filter": life level, change indication, reset | `sensor.nilan_compact_p_inlet_filter_life`, `sensor.nilan_compact_p_inlet_filter_days_remaining` (0 means change the filter), `button.nilan_compact_p_reset_inlet_filter` |
| Filter maintenance "Outlet Filter" | `sensor.nilan_compact_p_outlet_filter_life`, `sensor.nilan_compact_p_outlet_filter_days_remaining`, `button.nilan_compact_p_reset_outlet_filter` |
| Accessory information: serial number (MAC address) and firmware | Device information: MAC address and firmware version |

The integration also has entities that the plugin did not expose: separate room temperature, hot
water temperature and humidity sensors (the plugin showed these values only on its thermostats),
the operation mode, and the diagnostic sensors for working mode, fan speed setpoint, inlet fan
output and target sources. See the [README](../README.md#what-you-get) for the full list.

## 5. Apple Home

To use the Compact P in Apple Home again, set up the HomeKit Bridge as described in
[Apple Home through the HomeKit Bridge](homekit-bridge.md). That page also shows how to bridge the
same set of accessories as the plugin. The bridge creates one accessory per entity instead of one
accessory with several services, so rooms, names, scenes and automations must be recreated. You
can also move automations into Home Assistant itself.

## 6. Behaviour differences

- **Identity**: MAC address instead of IP address, as described above.
- **Fan**: setting a speed while ventilation is paused resumes ventilation first. The plugin wrote
  only the speed; the HomeKit Bridge needs this to start the fan from Apple Home.
- **Names**: the plugin's Auto mode is called Heat/Cool in Home Assistant; through the HomeKit
  Bridge it is Auto again. The hot-water state is called Heat pump in Home Assistant.
- **Climate action**: in ventilation, hot-water and undefined operation modes the climate entity
  reports Idle, where the plugin showed Off. Through the HomeKit Bridge it is expected to show as
  Off, as before.
- **Filters**: shown as sensors and reset buttons in Home Assistant. Apple Home no longer gets a
  filter maintenance service.
- **Errors**: a write that the controller does not accept shows an error in Home Assistant with
  the reason.
- **Logging**: a failing poll is logged once per outage, and the recovery once, in the Home
  Assistant log. The warnings for unavailable filter counters, fan output and working mode
  correspond to the plugin's and are also logged once.

## 7. Going back to the plugin

Disable the integration first, so it closes its connection: on **Settings** > **Devices &
services** > **Nilan CTS 700**, open the three-dot menu of the entry and select **Disable**. Then
enable the plugin again and restart Homebridge.
