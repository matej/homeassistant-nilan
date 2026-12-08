"""Register map, bounds and defaults of the CTS 700 (2015 register map)."""

from __future__ import annotations

from enum import IntEnum
from typing import Final


class Register(IntEnum):
    """Holding-register addresses of the CTS 700 2015 map.

    The addresses go on the wire unchanged as the PDU address. Every read uses
    function code 3 and every write function code 6.
    """

    SYSTEM_WORKING_MODE = 1047
    INLET_FILTER_REPLACEMENT_INTERVAL = 1326
    OUTLET_FILTER_REPLACEMENT_INTERVAL = 1327
    INLET_FILTER_ELAPSED_DAYS = 1328
    OUTLET_FILTER_ELAPSED_DAYS = 1329
    MAC_ADDRESS = 1330
    VENTILATION_MODE = 2402
    INLET_FAN_CONTROL = 4699
    PANEL_TEMPERATURE = 4713
    ACTUAL_HUMIDITY = 4716
    CURRENT_TIME = 4722
    PAUSE = 4727
    ROOM_TEMPERATURE_SETPOINT = 4746
    FAN_SPEED = 4747
    INLET_FILTER_RESET = 4756
    OUTLET_FILTER_RESET = 4757
    SOFTWARE_VERSION = 5065
    MASTER_SENSOR_TEMPERATURE = 5088
    OUTDOOR_TEMPERATURE = 5152
    DHW_TOP_TANK_TEMPERATURE = 5162
    OPERATION_MODE = 5432
    DHW_TEMPERATURE_SETPOINT = 5548
    FIRST_WEEK_PROGRAM = 573
    SECOND_WEEK_PROGRAM = 643
    THIRD_WEEK_PROGRAM = 713


ROOM_SETPOINT_MIN: Final = 5.0  # degrees Celsius (Modbus:391)
ROOM_SETPOINT_MAX: Final = 50.0
DHW_SETPOINT_MIN: Final = 10.0  # degrees Celsius (Modbus:398)
DHW_SETPOINT_MAX: Final = 65.0
FAN_SPEED_MIN: Final = 20  # percent (Modbus:384)
FAN_SPEED_MAX: Final = 100
WEEK_PROGRAM_RECORDS_PER_BLOCK: Final = 14
WEEK_PROGRAM_BLOCKS: Final = (
    Register.FIRST_WEEK_PROGRAM,
    Register.SECOND_WEEK_PROGRAM,
    Register.THIRD_WEEK_PROGRAM,
)
