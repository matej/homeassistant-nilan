# Apple Home through the HomeKit Bridge

The integration has no HomeKit code of its own. To control the Compact P from Apple Home, as with
the Homebridge plugin, expose its entities with Home Assistant's built-in
[HomeKit Bridge](https://www.home-assistant.io/integrations/homekit/) integration.

Nothing on this page has been observed in the Home app yet. Statements are marked as follows:

- **Verified**: checked in the HomeKit Bridge source code of the Home Assistant releases this
  integration supports (2026.11 and 2026.12), or by running the bridge's accessories of 2026.12
  against this integration with a simulated controller.
- **Expected**: follows from the source code or the documentation, but not confirmed.

The entity IDs below are the defaults for a device named "Nilan Compact P". If you renamed the
device or its entities, use your own IDs.

## Set up the bridge

1. Go to **Settings** > **Devices & services** > **Add integration** and select **HomeKit Bridge**.
2. Under **Domains to include**, select **Climate**, **Fan**, **Water heater** and **Sensor**.
3. Finish the flow, then pair the bridge: open the **HomeKit Pairing** notification in Home
   Assistant, and in the Home app select **Add Accessory** and scan the QR code.

Including the Sensor domain bridges every supported sensor in your Home Assistant, not only those
of the Compact P. To bridge selected entities only, select **Configure** on the bridge, set
**Inclusion mode** to include, and pick the entities. If you already have a bridge, add the
domains or entities to it the same way.

## What appears in Apple Home

With the four domains included, the bridge is expected to create the accessories below. The
subsections after the table say which parts are verified.

| Home Assistant entity | Apple Home accessory | Controls and values |
| --- | --- | --- |
| `climate.nilan_compact_p` | Thermostat | Off, Heat, Cool and Auto; current and target temperature; current humidity |
| `fan.nilan_compact_p_ventilation` | Fan | On and off (ventilation pause); speed in 1 % steps |
| `water_heater.nilan_compact_p_hot_water` | Thermostat | Heat and Off (hot-water pause); current and target temperature |
| `sensor.nilan_compact_p_outdoor_temperature`, `sensor.nilan_compact_p_panel_temperature`, `sensor.nilan_compact_p_room_temperature`, `sensor.nilan_compact_p_hot_water_temperature` | Temperature Sensor | Temperature |
| `sensor.nilan_compact_p_humidity` | Humidity Sensor | Relative humidity |

### Thermostat (room)

Verified:

- The climate entity is bridged as a Thermostat, not as a Heater Cooler, because it has neither
  fan modes nor swing modes.
- Auto in Apple Home is Heat/Cool (`heat_cool`) in Home Assistant: the bridge maps both
  `heat_cool` and `auto` to Auto.
- The current humidity is shown, because the climate entity reports `current_humidity`.
- Off, Heat and Cool map to the climate modes of the same name. Off pauses ventilation, so the Fan
  accessory turns off too. Heat, Cool and Auto resume ventilation and set the controller's forced
  operation mode.
- The target temperature can be set from 5 to 50 °C.

Expected:

- The current state is Heat while the controller heats, Cool while it cools, and Off otherwise.
  In ventilation, hot-water and undefined operation modes the climate entity reports `idle`, which
  the plugin also showed as Off.

### Fan

Verified:

- The speed changes in 1 % steps, because the fan entity has 100 speed steps.
- When Active and a speed arrive in the same request from Apple Home, the bridge only sets the
  speed; it does not turn the fan on. The integration therefore resumes paused ventilation itself
  whenever a speed above 0 is set, so the fan starts in either case.
- The fan shows as inactive while ventilation is paused, whether it was paused from Apple Home,
  Home Assistant or the control panel. The bridge keeps the last speed while the fan is off, and
  while the unit restarts the fan after a pause, which can take several minutes.

Expected:

- Turning the fan on in Apple Home may send the last speed along with it. That speed is then written
  as the user target, which overrides the week program's fan speed until its next entry.

What the integration does with the requests, as in the plugin: 0 % pauses ventilation, 1 % to 19 %
become 20 %, and the speed shown is the controller's effective inlet fan output, which automatic
controller functions can move away from the speed you set.

### Thermostat (hot water)

Verified (the bridge behaves this way since Home Assistant 2026.6):

- The water heater is bridged as a Thermostat whose only target modes are Heat and Off, because
  it supports turning on and off. The bridge does not use its operation modes.
- Off turns the water heater off, which pauses hot-water production. Heat turns it on.
- The accessory shows Off only while the water heater's state is `off`. Otherwise it shows Heat,
  for both the current and the target state.
- The target temperature can be set from 10 to 65 °C.

### Sensors

Verified:

- The four temperature sensors become Temperature Sensor accessories, and the humidity sensor a
  Humidity Sensor accessory.
- The Operation mode sensor is not bridged, because HomeKit has no matching sensor type.

### Diagnostic and configuration entities

Verified: the bridge leaves out entities that have an entity category unless you include them
explicitly. This covers the filter sensors, both reset buttons, and the Working mode, Fan speed
setpoint, Inlet fan output and target source sensors.

To include one anyway, select **Configure** on the bridge, set **Inclusion mode** to include, and
select the entity. In include mode, a domain in which you select no entities is included
completely; once you select entities in a domain, only those are bridged. For a bridge set up in
YAML, list the entity under `include_entities`.

Verified: of these entities, only the two reset buttons have a HomeKit counterpart. A button is
bridged as a switch that presses the button when it is turned on, which makes it easy to reset a
filter counter by accident. The filter and diagnostic sensors have no supported HomeKit sensor
type.

## Filter maintenance

The plugin showed filter life and a change indicator in Apple Home. The integration's filter
entities do not become a filter maintenance service through the bridge: they are left out by
default, and even when included they are not expected to be bridged (see above). Use a Home
Assistant automation on the `*_filter_days_remaining` sensors instead, for example the one in the
[README](../README.md#filters), and send the notification to the Home Assistant Companion app if
you want it on your iPhone.

The HomeKit Bridge documentation also describes a filter life sensor linked to a fan that is
bridged as an air purifier (`type: air_purifier` with `linked_filter_life_level_sensor` in
`entity_config`). This turns the Ventilation fan into an Air Purifier accessory, takes only one of
the two filters, and has not been tried with this integration.

## Match the Homebridge plugin

The plugin exposed a room thermostat with humidity, a fan, a hot-water thermostat, outside and
panel temperature sensors, and two filter maintenance services. To get the same set from the
bridge, apart from the filters, exclude the three sensors whose values the thermostats already
show:

- `sensor.nilan_compact_p_room_temperature`: the room thermostat's current temperature;
- `sensor.nilan_compact_p_hot_water_temperature`: the hot-water thermostat's current temperature;
- `sensor.nilan_compact_p_humidity`: the room thermostat's current humidity.

In the UI, select **Configure** on the bridge, set **Inclusion mode** to exclude, and select these
three entities. For a bridge set up in YAML:

```yaml
homekit:
  filter:
    include_domains:
      - climate
      - fan
      - water_heater
      - sensor
    exclude_entities:
      - sensor.nilan_compact_p_room_temperature
      - sensor.nilan_compact_p_hot_water_temperature
      - sensor.nilan_compact_p_humidity
```

## Differences from the Homebridge plugin

- Each entity is a separate accessory, instead of one accessory with several services. Rooms,
  names, scenes and automations in Apple Home have to be set up again; see
  [Migrating from homebridge-nilan](migrating-from-homebridge.md).
- Target temperatures are expected to change in 0.1 °C steps through the bridge; the plugin used
  0.5 °C for the room and 1 °C for hot water. The controller stores tenths of a degree, so the
  value you pick is written as it is.
- The hot-water thermostat offers only Heat and Off from Home Assistant 2026.6 on. The integration
  requires 2026.11, so this always applies.
- There is no Filter Maintenance service; see [Filter maintenance](#filter-maintenance).
- Accessory names are expected to come from the entity names, for example "Nilan Compact P
  Ventilation". Rename them in the Home app or in Home Assistant.

## If the room thermostat appears as a Heater Cooler

This should not happen, because the climate entity has no fan modes. If it does, select
**Configure** on the HomeKit Bridge entry under **Settings** > **Devices & services**, and in the
climate accessory step choose **Thermostat** for `climate.nilan_compact_p`. For a bridge set up in
YAML:

```yaml
homekit:
  entity_config:
    climate.nilan_compact_p:
      type: thermostat
```

Changing the accessory type keeps its room and name, but Home app scenes and automations that used
the old controls may have to be recreated.
