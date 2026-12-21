# CTS 700 register map

This page lists every Modbus register that the `aionilan` library (`aionilan.cts700`) reads or
writes, and how it decodes them. It is the protocol contract of the library: addresses, counts,
byte offsets, signedness, byte order, bounds and scaling must not change without a matching
change here.

## Origin

The map originates from the Homebridge plugin
[homebridge-nilan](https://github.com/matej/homebridge-nilan) 2.0, which uses the same registers
with the same decoding and was tested extensively on the author's Compact P. It is the 2015
register layout of the older, non-touchscreen CTS 700. A second register map in the 20xxx address
range exists and is not implemented. The touchscreen CTS 700 and the CTS 602 are not supported.

The plugin follows Nilan's *CTS 700 Modbus Registers Description*, revision 2.01 (last updated
2016-03-11). Nilan no longer hosts it at its original URL, but a
[preserved copy is available from the Internet Archive](https://web.archive.org/web/20250204012946id_/https://symlink.dk/stuff/CTS700_MODBUS-rev%202.01.pdf).

## Transport

| Setting | Value |
| --- | --- |
| Protocol | Modbus TCP |
| Port | 502 |
| Unit ID | 1 |
| Transaction ID | 0 to 255, then wraps |
| Timeout | 5 seconds per request and for connecting |
| Reconnect delay | 10 seconds after the connection was dropped (timeout, socket error, malformed response) or a connect failed; requests in between fail at once |
| Reads | Function code 03, Read Holding Registers |
| Writes | Function code 06, Write Single Register |
| Connections | One TCP connection and one request in flight at a time |

Addresses below are the zero-based protocol addresses that are sent on the wire unchanged. Tools
that number registers from 1 show each register one higher.

A single register is an unsigned 16-bit value on the wire. "int16" below means the value is read
as two's complement: a raw value of 0x8000 or more stands for the raw value minus 0x10000, so
0xFFC9 is -55, which is -5.5 °C. Temperatures are stored in tenths of a degree Celsius.

## Registers

"Optional" registers were first read in plugin 2.0, so older installations never exercised them.
When the controller rejects such a register with a Modbus exception or returns a value outside its
range, the value is reported as unavailable and the integration falls back (see the notes column).
A timeout or connection error on an optional register still fails the whole poll. A required
register outside its range fails the poll.

| Address | Count | `Register` member | Access | Content | Type | Decoding | Bounds on read | Required |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 573 | 70 | `FIRST_WEEK_PROGRAM` | R | Week program records 1 to 14 | 140 bytes | 14 records of 10 bytes, see [Week program](#week-program) | exactly 70 registers | when the schedule is read |
| 643 | 70 | `SECOND_WEEK_PROGRAM` | R | Week program records 15 to 28 | 140 bytes | as above | as above | as above |
| 713 | 70 | `THIRD_WEEK_PROGRAM` | R | Week program records 29 to 42 | 140 bytes | as above | as above | as above |
| 1047 | 1 | `SYSTEM_WORKING_MODE` | R | System working mode | uint16 | 0 Idle, 1 Auto, 2 Extended operate, 3 Manual, 4 LON, 5 Service | outside 0..5: unavailable | optional; without it the integration shows the user temperature targets |
| 1326 | 1 | `INLET_FILTER_REPLACEMENT_INTERVAL` | R | Inlet filter replacement interval | uint16 | days | below 30 or above 360: unavailable | optional; without it the inlet filter sensors are unknown |
| 1327 | 1 | `OUTLET_FILTER_REPLACEMENT_INTERVAL` | R | Outlet filter replacement interval | uint16 | days | below 30 or above 360: unavailable | optional; as above for the outlet filter |
| 1328 | 1 | `INLET_FILTER_ELAPSED_DAYS` | R | Days since the inlet filter counter was reset | uint16 | days | above 360: unavailable | optional; as for 1326 |
| 1329 | 1 | `OUTLET_FILTER_ELAPSED_DAYS` | R | Days since the outlet filter counter was reset | uint16 | days | above 360: unavailable | optional; as for 1327 |
| 1330 | 8 | `MAC_ADDRESS` | R | MAC address of the main board | 16 bytes | first 6 bytes as two-digit upper-case hex, joined by `:` | none | required, read at setup |
| 2402 | 1 | `VENTILATION_MODE` | R/W | Forced operation mode | uint16 | 0 Auto, 1 Cooling, 2 Heating | outside 0..2: error | required |
| 4699 | 1 | `INLET_FAN_CONTROL` | R | Effective inlet fan output | uint16 | percent | outside 0..100: unavailable | optional; without it the fan shows the user target from 4747 |
| 4713 | 1 | `PANEL_TEMPERATURE` | R | Temperature at the control panel | int16 | value / 10 °C | none | required |
| 4716 | 1 | `ACTUAL_HUMIDITY` | R | Relative humidity | uint16 | percent | outside 0..100: error | required |
| 4722 | 4 | `CURRENT_TIME` | R | Controller date and time | 8 bytes | see [Controller time](#controller-time) | exactly 4 registers | required |
| 4727 | 1 | `PAUSE` | R/W | Pause | uint16 | 0 none, 1 ventilation, 2 hot water, 3 both (bit 0 ventilation, bit 1 hot water) | outside 0..3: error | required |
| 4746 | 1 | `ROOM_TEMPERATURE_SETPOINT` | R/W | User room temperature target | int16 | value / 10 °C | none on read; writes 5 to 50 °C | required |
| 4747 | 1 | `FAN_SPEED` | R/W | User fan speed target | uint16 | percent | outside 0..100: error; writes 20 to 100 % | required |
| 4756 | 1 | `INLET_FILTER_RESET` | W | Reset the inlet filter counter | uint16 | write 1 | - | - |
| 4757 | 1 | `OUTLET_FILTER_RESET` | W | Reset the outlet filter counter | uint16 | write 1 | - | - |
| 5065 | 2 | `SOFTWARE_VERSION` | R | Controller software version | 4 bytes | see [Software version](#software-version) | none | required, read at setup |
| 5088 | 1 | `MASTER_SENSOR_TEMPERATURE` | R | Room temperature: the master sensor used for regulation | int16 | value / 10 °C | none | required |
| 5152 | 1 | `OUTDOOR_TEMPERATURE` | R | Outdoor temperature | int16 | value / 10 °C | none | required |
| 5162 | 1 | `DHW_TOP_TANK_TEMPERATURE` | R | Hot-water tank temperature at the top (T11) | int16 | value / 10 °C | none | required |
| 5432 | 1 | `OPERATION_MODE` | R | Current regulation mode | uint16 | 0 Undefined, 1 Cooling, 2 Heating, 3 Ventilation, 4 Hot water | outside 0..4: error | required |
| 5548 | 1 | `DHW_TEMPERATURE_SETPOINT` | R/W | User hot-water temperature target | int16 | value / 10 °C | none on read; writes 10 to 65 °C | required |

A read that returns fewer or more registers than requested is an error. A single-register read
that returns nothing is an error.

## Writes

Writes happen only after an explicit user action. Each one is a single Function 06 request; the
controller echoes the address and value. If the echoed value differs from the one sent, the write
is reported as failed and is not retried.

| Register | Accepted values | Encoding |
| --- | --- | --- |
| 4746 room temperature target | 5 to 50 °C | value × 10, rounded half up (ties toward positive infinity, like JavaScript `Math.round`); 21.5 °C is written as 215 |
| 5548 hot-water temperature target | 10 to 65 °C | as above |
| 4747 fan speed target | 20 to 100 % | rounded down: 55.9 % is written as 55 |
| 2402 forced operation mode | 0 Auto, 1 Cooling, 2 Heating | as is |
| 4727 pause | one bit at a time | read the register, set or clear bit 0 (ventilation) or bit 1 (hot water), write it back; always written, even when unchanged |
| 4756, 4757 filter resets | 1 | as is |

Values outside the accepted range, `NaN` and infinities are refused before any request is sent.

The pause register controls ventilation and hot-water production together. The library changes
one bit per write and serializes these read-modify-write operations, so two changes at the same
time cannot overwrite each other's bit. There is deliberately no way to write the whole register.
A poll may still run between the read and the write, as in the plugin.

## Controller time

Register 4722, 4 registers (8 bytes). Bytes 0 to 6 are signed bytes:

| Byte | Field |
| --- | --- |
| 0 | second |
| 1 | minute |
| 2 | hour |
| 3 | day of the month |
| 4 | week day, 1 to 7 |
| 5 | month |
| 6 | year, two digits, counted from 2000 |
| 7 | ignored |

Example: registers `0x1E2D 0x0E10 0x0708 0x1A00` are 30 s, 45 min, 14 h, day 16, week day 7,
month 8, year 26.

## MAC address

Register 1330, 8 registers (16 bytes). The first 6 bytes are the MAC address; the rest is reserved.
Registers `0x0011 0x2233 0x4455 0 0 0 0 0` are `00:11:22:33:44:55`. The integration uses this
address as the identity of the unit.

## Software version

Register 5065, 2 registers (4 bytes): byte 0 is the major number (signed), bytes 1 and 2 the
middle number (signed 16-bit, big-endian), byte 3 the minor number (signed). The version is shown
as `minor.middle.major`, which matches the control panel. Registers `0x0102 0x0304` are `4.515.1`.

## Week program

Each block holds up to 14 records of 10 bytes, big-endian:

| Byte | Field | Type | Scale |
| --- | --- | --- | --- |
| 0 | week day, 1 to 7; **0 ends the program** | int8 | |
| 1 | hour | int8 | |
| 2 | minute | int8 | |
| 3-4 | room temperature target | int16 | / 10 °C |
| 5-6 | hot-water temperature target | int16 | / 10 °C |
| 7 | flags | int8 | bitmask, not interpreted |
| 8-9 | fan speed | int16 | percent |

The panel accepts a room target of 5 to 40 °C and a hot-water target of 10 to 65 °C in a week
program entry (CTS700 operating instructions, "Add week program"), the same hot-water range as the
user register 5548. The library does not limit decoded values, but it saves no override snapshot
whose record lies outside the user-target ranges (room 5 to 50 °C, hot water 10 to 65 °C), because
such a snapshot could not be restored.

Reading: block 573 is always read. Block 643 is read only when block 573 held 14 records, and
block 713 only when block 643 held 14 records. Records are used in controller order.

Active record: with no records there is no active record, and a single record is always active.
Otherwise each record's minute of the week is `(week day - 1) × 1440 + hour × 60 + minute`. The
active record is the latest one at or before the controller's current minute of the week. When the
week has not reached its first record yet, the last record of the week is active (wrap-around).
Of two records with the same minute, the later one in controller order wins. Seconds are ignored.

The integration reads the week program only when the **Read week schedule** option is on and the
system working mode (1047) is Auto, and at most once per controller minute. It never writes the
week program or copies schedule values into the user registers.

## Poll order

One poll sends these requests in this order, one request per register or block. This is the only
sequence proven on hardware, so it is kept exactly, and adjacent registers are not combined into
one request. Optional registers are marked with `*`.

1. Readings: 5088, 5152, 4713, 4716, 4699\*, 1326\*, 1328\*, 1327\*, 1329\*, 5162, 4722 (4 registers).
2. Settings: 1047\*, 4727, 4747, 4746, 5548, 2402, 5432.
3. Week program, when it is due: 573, then 643 and 713 as described above.

Setup reads 1330 (8 registers) and then 5065 (2 registers).

## Observed controller behaviour

Read-only captures made with the plugin's diagnostic tool around a real week-schedule transition
showed the following:

- The controller keeps the user fan target in 4747 while it applies the active schedule's fan
  speed to the inlet fan output in 4699.
- The system working mode in 1047 stayed Auto before and after the transition. The working mode
  therefore does not tell whether the schedule or a temporary user target is in control.

For this reason a change of a user temperature register (4746 or 5548) is treated as an override
of the schedule, whether it comes from Home Assistant, the control panel or another Modbus client,
until the active schedule record changes. The fan does not use this inference: its speed is the
effective output from 4699, which humidity control, cooling, balancing and other automatic
functions can change without any write to 4747.

## Not used

The integration does not read the bottom hot-water tank temperature (5163, T12), the outlet fan
output (4700), the year programs, or settings that require CTS 700 authentication. It uses only the
time-based software filter counters.
