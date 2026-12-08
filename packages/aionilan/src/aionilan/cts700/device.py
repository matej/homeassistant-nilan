"""Nilan CTS 700 device: register reads and explicit writes over a ModbusTransport."""

from __future__ import annotations

import asyncio
import math
from typing import TYPE_CHECKING, Final

from ..exceptions import InvalidRegisterValueError, NilanError, NilanValueError
from .codec import (
    decode_datetime,
    decode_enum,
    decode_filter_elapsed,
    decode_filter_interval,
    decode_mac,
    decode_percentage,
    decode_software_version,
    decode_temperature,
    encode_percentage,
    encode_temperature,
)
from .const import (
    DHW_SETPOINT_MAX,
    DHW_SETPOINT_MIN,
    FAN_SPEED_MAX,
    FAN_SPEED_MIN,
    ROOM_SETPOINT_MAX,
    ROOM_SETPOINT_MIN,
    WEEK_PROGRAM_BLOCKS,
    WEEK_PROGRAM_RECORDS_PER_BLOCK,
    Register,
)
from .models import (
    ControllerDateTime,
    Metadata,
    OperationMode,
    PauseOption,
    Readings,
    Settings,
    SystemWorkingMode,
    VentilationMode,
    WeekScheduleRecord,
)
from .schedule import find_active_week_record, parse_week_program_block

if TYPE_CHECKING:
    from collections.abc import Awaitable
    from enum import IntEnum

    from ..modbus import ModbusTransport

_MAC_ADDRESS_COUNT: Final = 8
_SOFTWARE_VERSION_COUNT: Final = 2
_CURRENT_TIME_COUNT: Final = 4
_WEEK_PROGRAM_BLOCK_COUNT: Final = 70  # 14 records of 10 bytes
_OUT_OF_RANGE: Final = "Value outside of acceptable range."
_NOT_A_NUMBER: Final = "Value must be a finite number."
_INVALID_MODE: Final = "Invalid ventilation mode value."


class CTS700:
    """Nilan CTS 700 (2015 register map) over a ModbusTransport.

    Holds no socket and starts no tasks. Each transport call is one request, and the
    transport serializes them. Only the two pause setters take an additional lock.
    Reads never write; registers are written only by the explicit setters.
    """

    def __init__(self, transport: ModbusTransport) -> None:
        """Wrap `transport`; performs no I/O."""
        self._transport = transport
        self._pause_lock = asyncio.Lock()

    @property
    def transport(self) -> ModbusTransport:
        """The transport that every request goes through."""
        return self._transport

    async def fetch_metadata(self) -> Metadata:
        """Read the MAC address (1330), then the software version (5065).

        Raise NilanConnectionError, ModbusExceptionResponse or
        InvalidRegisterValueError.
        """
        mac = await self._read_block(Register.MAC_ADDRESS, _MAC_ADDRESS_COUNT)
        version = await self._read_block(
            Register.SOFTWARE_VERSION, _SOFTWARE_VERSION_COUNT
        )
        return Metadata(
            mac_address=decode_mac(mac),
            software_version=decode_software_version(version),
        )

    async def fetch_readings(self) -> Readings:
        """Read the 11 sensor values, one request each, in the plugin's order.

        The optional registers 4699, 1326, 1328, 1327 and 1329 yield None when the
        controller rejects them or reports an out-of-range value while the link is
        still up. Raise NilanConnectionError, also when it happens on an optional
        register, and ModbusExceptionResponse or InvalidRegisterValueError for a
        required register.
        """
        room = await self._read_temperature(Register.MASTER_SENSOR_TEMPERATURE)
        outdoor = await self._read_temperature(Register.OUTDOOR_TEMPERATURE)
        panel = await self._read_temperature(Register.PANEL_TEMPERATURE)
        humidity = await self._read_percentage(Register.ACTUAL_HUMIDITY)
        fan_output = await self._read_optional(
            self._read_percentage(Register.INLET_FAN_CONTROL)
        )
        inlet_interval = await self._read_optional(
            self._read_filter_interval(Register.INLET_FILTER_REPLACEMENT_INTERVAL)
        )
        inlet_elapsed = await self._read_optional(
            self._read_filter_elapsed(Register.INLET_FILTER_ELAPSED_DAYS)
        )
        outlet_interval = await self._read_optional(
            self._read_filter_interval(Register.OUTLET_FILTER_REPLACEMENT_INTERVAL)
        )
        outlet_elapsed = await self._read_optional(
            self._read_filter_elapsed(Register.OUTLET_FILTER_ELAPSED_DAYS)
        )
        dhw = await self._read_temperature(Register.DHW_TOP_TANK_TEMPERATURE)
        controller_time = await self._read_datetime()
        return Readings(
            room_temperature=room,
            outdoor_temperature=outdoor,
            panel_temperature=panel,
            humidity=humidity,
            inlet_fan_output=fan_output,
            inlet_filter_replacement_interval=inlet_interval,
            inlet_filter_elapsed_days=inlet_elapsed,
            outlet_filter_replacement_interval=outlet_interval,
            outlet_filter_elapsed_days=outlet_elapsed,
            dhw_tank_top_temperature=dhw,
            controller_time=controller_time,
        )

    async def fetch_settings(self) -> Settings:
        """Read the 7 settings, one request each, in the plugin's order.

        The optional register 1047 yields None under the same rules as the optional
        readings. Errors are raised as in fetch_readings.
        """
        working_mode = await self._read_optional(
            self._read_enum(SystemWorkingMode, Register.SYSTEM_WORKING_MODE)
        )
        pause = await self._read_enum(PauseOption, Register.PAUSE)
        fan_speed = await self._read_percentage(Register.FAN_SPEED)
        room = await self._read_temperature(Register.ROOM_TEMPERATURE_SETPOINT)
        dhw = await self._read_temperature(Register.DHW_TEMPERATURE_SETPOINT)
        ventilation_mode = await self._read_enum(
            VentilationMode, Register.VENTILATION_MODE
        )
        operation_mode = await self._read_enum(OperationMode, Register.OPERATION_MODE)
        return Settings(
            system_working_mode=working_mode,
            pause=pause,
            fan_speed=fan_speed,
            room_temperature_setpoint=room,
            dhw_temperature_setpoint=dhw,
            ventilation_mode=ventilation_mode,
            operation_mode=operation_mode,
        )

    async def fetch_week_program(self) -> tuple[WeekScheduleRecord, ...]:
        """Read the week program and return its records in controller order.

        Block 573 is always read, 643 only if 573 held 14 records, and 713 only if 643
        held 14 records. Raise NilanConnectionError, ModbusExceptionResponse or
        InvalidRegisterValueError.
        """
        records: list[WeekScheduleRecord] = []
        for register in WEEK_PROGRAM_BLOCKS:
            registers = await self._read_block(register, _WEEK_PROGRAM_BLOCK_COUNT)
            block = parse_week_program_block(registers)
            records.extend(block)
            if len(block) < WEEK_PROGRAM_RECORDS_PER_BLOCK:
                break
        return tuple(records)

    async def fetch_active_week_program(
        self, now: ControllerDateTime
    ) -> WeekScheduleRecord | None:
        """Read the week program and return the record active at `now`, or None."""
        return find_active_week_record(await self.fetch_week_program(), now)

    async def set_fan_speed(self, percent: float) -> int:
        """Write the user fan speed (4747) and return the integer written.

        `percent` must be a finite number from 20 to 100; it is rounded down. Raise
        NilanValueError before any I/O, or NilanWriteError, ModbusExceptionResponse or
        NilanConnectionError.
        """
        raw = encode_percentage(_checked_number(percent, FAN_SPEED_MIN, FAN_SPEED_MAX))
        await self._transport.write_register(Register.FAN_SPEED, raw)
        return raw

    async def set_room_temperature_setpoint(self, celsius: float) -> float:
        """Write the user room temperature (4746) and return the value written.

        `celsius` must be a finite number from 5 to 50. It is written in tenths,
        rounded with js_round, and returned in degrees Celsius. Raise like
        set_fan_speed.
        """
        value = _checked_number(celsius, ROOM_SETPOINT_MIN, ROOM_SETPOINT_MAX)
        raw = encode_temperature(value)
        await self._transport.write_register(Register.ROOM_TEMPERATURE_SETPOINT, raw)
        return decode_temperature(raw)

    async def set_dhw_temperature_setpoint(self, celsius: float) -> float:
        """Write the user hot-water temperature (5548) and return the value written.

        `celsius` must be a finite number from 10 to 65. It is written in tenths,
        rounded with js_round, and returned in degrees Celsius. Raise like
        set_fan_speed.
        """
        value = _checked_number(celsius, DHW_SETPOINT_MIN, DHW_SETPOINT_MAX)
        raw = encode_temperature(value)
        await self._transport.write_register(Register.DHW_TEMPERATURE_SETPOINT, raw)
        return decode_temperature(raw)

    async def set_ventilation_mode(self, mode: VentilationMode) -> VentilationMode:
        """Write the forced operation mode (2402) and return the mode written.

        `mode` must be a VentilationMode member or its int value, else NilanValueError
        is raised before any I/O. Raise like set_fan_speed otherwise.
        """
        member = _checked_ventilation_mode(mode)
        await self._transport.write_register(Register.VENTILATION_MODE, member)
        return member

    async def set_ventilation_paused(self, paused: bool) -> PauseOption:
        """Pause or resume ventilation through bit 0 of the pause register (4727).

        A read-modify-write that preserves bit 1 (hot water) and always writes, even
        when the bit does not change. Return the pause value written. Raise
        InvalidRegisterValueError when the current value is outside 0..3, or
        NilanWriteError, ModbusExceptionResponse or NilanConnectionError.
        """
        return await self._set_pause_bit(PauseOption.VENTILATION, paused=paused)

    async def set_dhw_paused(self, paused: bool) -> PauseOption:
        """Pause or resume hot water through bit 1 of the pause register (4727).

        A read-modify-write that preserves bit 0 (ventilation); otherwise like
        set_ventilation_paused.
        """
        return await self._set_pause_bit(PauseOption.DHW, paused=paused)

    async def reset_inlet_filter(self) -> None:
        """Reset the inlet filter counter by writing 1 to 4756.

        Raise NilanWriteError, ModbusExceptionResponse or NilanConnectionError.
        """
        await self._transport.write_register(Register.INLET_FILTER_RESET, 1)

    async def reset_outlet_filter(self) -> None:
        """Reset the outlet filter counter by writing 1 to 4757.

        Raise like reset_inlet_filter.
        """
        await self._transport.write_register(Register.OUTLET_FILTER_RESET, 1)

    async def _set_pause_bit(self, bit: PauseOption, *, paused: bool) -> PauseOption:
        """Set or clear one pause bit under the pause lock (writePauseComponent).

        The lock is FIFO, so concurrent pause changes never lose a bit, and a failed
        change releases it for the next one. Other requests may still run between
        the read and the write, as in the plugin.
        """
        async with self._pause_lock:
            current = await self._read_enum(PauseOption, Register.PAUSE)
            updated = PauseOption(current | bit if paused else current & ~bit)
            await self._transport.write_register(Register.PAUSE, updated)
            return updated

    async def _read_optional[T](self, read: Awaitable[T]) -> T | None:
        """Await a read of a register first read in plugin 2.0 (readOptional).

        A Modbus exception or an out-of-range value leaves the link up and yields
        None. A timeout or socket error has dropped the link and is raised.
        """
        try:
            return await read
        except NilanError:
            if not self._transport.connected:
                raise
            return None

    async def _read_single(self, register: Register) -> int:
        """Read one register; an empty result raises InvalidRegisterValueError."""
        values = await self._transport.read_holding_registers(register, 1)
        if not values:
            raise InvalidRegisterValueError(register, None, "No result returned.")
        return values[0]

    async def _read_block(self, register: Register, count: int) -> list[int]:
        """Read exactly `count` registers or raise InvalidRegisterValueError."""
        values = await self._transport.read_holding_registers(register, count)
        if len(values) != count:
            raise InvalidRegisterValueError(register, None, "Invalid result returned.")
        return values

    async def _read_temperature(self, register: Register) -> float:
        """Read a signed temperature in tenths and return degrees Celsius."""
        return decode_temperature(await self._read_single(register))

    async def _read_percentage(self, register: Register) -> int:
        """Read a percentage; a value above 100 raises InvalidRegisterValueError."""
        return decode_percentage(register, await self._read_single(register))

    async def _read_filter_interval(self, register: Register) -> int | None:
        """Read a filter replacement interval in days; None outside 30..360."""
        return decode_filter_interval(await self._read_single(register))

    async def _read_filter_elapsed(self, register: Register) -> int | None:
        """Read the elapsed filter days; None above 360."""
        return decode_filter_elapsed(await self._read_single(register))

    async def _read_enum[E: IntEnum](self, enum_cls: type[E], register: Register) -> E:
        """Read an enum register; an unknown value raises InvalidRegisterValueError."""
        return decode_enum(enum_cls, register, await self._read_single(register))

    async def _read_datetime(self) -> ControllerDateTime:
        """Read the controller clock (4722, 4 registers)."""
        registers = await self._read_block(Register.CURRENT_TIME, _CURRENT_TIME_COUNT)
        return ControllerDateTime(*decode_datetime(registers))


def _checked_number(value: object, minimum: float, maximum: float) -> float:
    """Return `value` if it is a finite number within the bounds.

    Raise NilanValueError for a bool, a non-number, NaN or an infinity, and then for a
    value outside the bounds (Modbus:384, 391, 398).
    """
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise NilanValueError(_NOT_A_NUMBER)
    if isinstance(value, float) and not math.isfinite(value):
        raise NilanValueError(_NOT_A_NUMBER)
    if not minimum <= value <= maximum:
        raise NilanValueError(_OUT_OF_RANGE)
    return value


def _checked_ventilation_mode(mode: object) -> VentilationMode:
    """Return `mode` as a VentilationMode member, or raise NilanValueError."""
    if isinstance(mode, bool) or not isinstance(mode, int):
        raise NilanValueError(_INVALID_MODE)
    try:
        return VentilationMode(mode)
    except ValueError as err:
        raise NilanValueError(_INVALID_MODE) from err
