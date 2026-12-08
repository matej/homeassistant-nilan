"""Tests for CTS700 reads; ports of the plugin's read tests and more."""

import pytest

from aionilan import (
    InvalidRegisterValueError,
    ModbusExceptionResponse,
    ModbusTransport,
    NilanTimeoutError,
)
from aionilan.cts700 import (
    CTS700,
    ControllerDateTime,
    Metadata,
    OperationMode,
    PauseOption,
    Readings,
    Register,
    Settings,
    SystemWorkingMode,
    VentilationMode,
)
from conftest import CURRENT_TIME, FakeTransport, healthy_registers

# The request order of one poll, one request per register (plan section 3).
READINGS_REQUESTS = [
    (5088, 1),
    (5152, 1),
    (4713, 1),
    (4716, 1),
    (4699, 1),
    (1326, 1),
    (1328, 1),
    (1327, 1),
    (1329, 1),
    (5162, 1),
    (4722, 4),
]
SETTINGS_REQUESTS = [
    (1047, 1),
    (4727, 1),
    (4747, 1),
    (4746, 1),
    (5548, 1),
    (2402, 1),
    (5432, 1),
]


def test_transport_is_exposed(transport: FakeTransport) -> None:
    assert CTS700(transport).transport is transport
    assert isinstance(transport, ModbusTransport)


async def test_fetch_metadata(transport: FakeTransport) -> None:
    transport.registers[Register.MAC_ADDRESS] = [0x0011, 0x2233, 0x4455, 0, 0, 0, 0, 0]
    transport.registers[Register.SOFTWARE_VERSION] = [0x0102, 0x0304]

    metadata = await CTS700(transport).fetch_metadata()

    assert metadata == Metadata(
        mac_address="00:11:22:33:44:55",
        software_version="4.515.1",
    )
    assert transport.reads == [(1330, 8), (5065, 2)]


async def test_fetch_metadata_rejects_a_short_mac_block(
    transport: FakeTransport,
) -> None:
    transport.registers[Register.MAC_ADDRESS] = [0x0011, 0x2233, 0x4455]

    with pytest.raises(InvalidRegisterValueError) as exc_info:
        await CTS700(transport).fetch_metadata()

    assert str(exc_info.value) == "Invalid result returned."
    assert exc_info.value.register == Register.MAC_ADDRESS


async def test_fetch_readings_decodes_values() -> None:
    transport = FakeTransport(healthy_registers())

    readings = await CTS700(transport).fetch_readings()

    assert readings == Readings(
        room_temperature=21.5,
        outdoor_temperature=-5.5,
        panel_temperature=20.3,
        humidity=48,
        inlet_fan_output=55,
        inlet_filter_replacement_interval=90,
        inlet_filter_elapsed_days=59,
        outlet_filter_replacement_interval=90,
        outlet_filter_elapsed_days=90,
        dhw_tank_top_temperature=52.1,
        controller_time=ControllerDateTime(30, 45, 14, 16, 7, 8, 26),
    )
    assert transport.reads == READINGS_REQUESTS


async def test_invalid_filter_counters_become_none() -> None:
    registers = healthy_registers()
    registers[Register.OUTDOOR_TEMPERATURE] = 100
    registers[Register.INLET_FILTER_REPLACEMENT_INTERVAL] = 0
    registers[Register.OUTLET_FILTER_ELAPSED_DAYS] = 400

    readings = await CTS700(FakeTransport(registers)).fetch_readings()

    assert readings.room_temperature == 21.5
    assert readings.outdoor_temperature == 10.0
    assert readings.humidity == 48
    assert readings.inlet_filter_replacement_interval is None
    assert readings.inlet_filter_elapsed_days == 59
    assert readings.outlet_filter_replacement_interval == 90
    assert readings.outlet_filter_elapsed_days is None
    assert readings.inlet_filter is None
    assert readings.outlet_filter is None


async def test_optional_registers_rejected_or_out_of_range_are_none(
    transport: FakeTransport,
) -> None:
    transport.registers[Register.MASTER_SENSOR_TEMPERATURE] = 215
    transport.registers[Register.OUTDOOR_TEMPERATURE] = 100
    transport.registers[Register.PANEL_TEMPERATURE] = 203
    transport.registers[Register.ACTUAL_HUMIDITY] = 48
    transport.registers[Register.INLET_FAN_CONTROL] = 150
    transport.registers[Register.DHW_TOP_TANK_TEMPERATURE] = 521
    transport.registers[Register.CURRENT_TIME] = list(CURRENT_TIME)

    readings = await CTS700(transport).fetch_readings()

    assert readings.room_temperature == 21.5
    assert readings.humidity == 48
    assert readings.inlet_fan_output is None
    assert readings.inlet_filter_replacement_interval is None
    assert readings.inlet_filter_elapsed_days is None
    assert readings.outlet_filter_replacement_interval is None
    assert readings.outlet_filter_elapsed_days is None
    assert readings.dhw_tank_top_temperature == 52.1
    assert transport.connected
    assert transport.reads == READINGS_REQUESTS


async def test_optional_register_connection_failure_is_raised() -> None:
    registers = healthy_registers()
    registers[Register.INLET_FAN_CONTROL] = NilanTimeoutError("Timed out.")
    transport = FakeTransport(registers)

    with pytest.raises(NilanTimeoutError):
        await CTS700(transport).fetch_readings()

    assert not transport.connected
    assert transport.reads[-1] == (4699, 1)


async def test_required_register_rejection_is_raised() -> None:
    registers = healthy_registers()
    del registers[Register.MASTER_SENSOR_TEMPERATURE]

    with pytest.raises(ModbusExceptionResponse):
        await CTS700(FakeTransport(registers)).fetch_readings()


async def test_wrong_register_count_fails() -> None:
    registers = healthy_registers()
    registers[Register.CURRENT_TIME] = CURRENT_TIME[:3]

    with pytest.raises(InvalidRegisterValueError) as exc_info:
        await CTS700(FakeTransport(registers)).fetch_readings()

    assert str(exc_info.value) == "Invalid result returned."
    assert exc_info.value.value is None


async def test_empty_single_register_result_fails() -> None:
    registers = healthy_registers()
    registers[Register.MASTER_SENSOR_TEMPERATURE] = []

    with pytest.raises(InvalidRegisterValueError) as exc_info:
        await CTS700(FakeTransport(registers)).fetch_readings()

    assert str(exc_info.value) == "No result returned."


async def test_unreadable_working_mode_is_none(transport: FakeTransport) -> None:
    transport.registers[Register.PAUSE] = PauseOption.DISABLED.value
    transport.registers[Register.FAN_SPEED] = 60
    transport.registers[Register.ROOM_TEMPERATURE_SETPOINT] = 225
    transport.registers[Register.DHW_TEMPERATURE_SETPOINT] = 500
    transport.registers[Register.VENTILATION_MODE] = VentilationMode.AUTO.value
    transport.registers[Register.OPERATION_MODE] = OperationMode.HEATING.value

    settings = await CTS700(transport).fetch_settings()

    assert settings.system_working_mode is None
    assert settings.fan_speed == 60
    assert settings.room_temperature_setpoint == 22.5
    assert transport.connected


async def test_out_of_range_working_mode_is_none() -> None:
    registers = healthy_registers()
    registers[Register.SYSTEM_WORKING_MODE] = 6

    settings = await CTS700(FakeTransport(registers)).fetch_settings()

    assert settings.system_working_mode is None
    assert settings.pause is PauseOption.DHW


async def test_fetch_settings_decodes_values() -> None:
    transport = FakeTransport(healthy_registers())

    settings = await CTS700(transport).fetch_settings()

    assert settings == Settings(
        system_working_mode=SystemWorkingMode.MANUAL,
        pause=PauseOption.DHW,
        fan_speed=60,
        room_temperature_setpoint=22.5,
        dhw_temperature_setpoint=50.0,
        ventilation_mode=VentilationMode.HEATING,
        operation_mode=OperationMode.HEATING,
    )
    assert transport.reads == SETTINGS_REQUESTS


async def test_required_percentage_out_of_range_fails(
    transport: FakeTransport,
) -> None:
    transport.registers[Register.PAUSE] = PauseOption.DISABLED.value
    transport.registers[Register.FAN_SPEED] = 101

    with pytest.raises(InvalidRegisterValueError) as exc_info:
        await CTS700(transport).fetch_settings()

    assert str(exc_info.value) == "Value outside of acceptable range."
    assert (exc_info.value.register, exc_info.value.value) == (4747, 101)


@pytest.mark.parametrize(
    ("register", "raw", "message"),
    [
        (Register.PAUSE, 4, "Invalid pause option value."),
        (Register.VENTILATION_MODE, 3, "Invalid ventilation mode value."),
        (Register.OPERATION_MODE, 5, "Invalid operation mode value."),
    ],
)
async def test_required_enum_out_of_range_fails(
    register: Register,
    raw: int,
    message: str,
) -> None:
    registers = healthy_registers()
    registers[register] = raw

    with pytest.raises(InvalidRegisterValueError) as exc_info:
        await CTS700(FakeTransport(registers)).fetch_settings()

    assert str(exc_info.value) == message
    assert (exc_info.value.register, exc_info.value.value) == (register, raw)
