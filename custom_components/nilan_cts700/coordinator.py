"""Data update coordinator for the Nilan CTS 700 integration."""

import time
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, override

from aionilan import ModbusTcpClient, NilanError, NilanValueError
from aionilan.cts700 import (
    CTS700,
    ControllerDateTime,
    Metadata,
    Readings,
    ResolvedTargets,
    Settings,
    SystemWorkingMode,
    TargetKind,
    TargetResolver,
    TargetSource,
    UserTargets,
    VentilationMode,
    WeekScheduleRecord,
    snapshot_state_equal,
)
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CHECKPOINT_INTERVAL,
    CONF_SCHEDULE,
    DEFAULT_SCHEDULE,
    DOMAIN,
    LOGGER,
    REFRESH_COOLDOWN,
    STORAGE_KEY,
    STORAGE_VERSION,
    UPDATE_INTERVAL,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable

    from homeassistant.config_entries import ConfigEntry

type NilanConfigEntry = ConfigEntry[NilanCoordinator]


@dataclass(frozen=True, slots=True)
class CTS700Data:
    """State of the controller after a poll, as the entities show it."""

    readings: Readings
    settings: Settings
    # Displayed targets: the schedule values, or the user registers for overrides.
    targets: ResolvedTargets
    # Active week program record used by this poll; None when it was not read.
    schedule: WeekScheduleRecord | None


class NilanCoordinator(DataUpdateCoordinator[CTS700Data]):
    """Poll a CTS 700 controller and carry out the writes users request.

    The poll is a port of `updateFromDevice` of the Homebridge plugin. It only
    reads: the week schedule is never written to the controller. The write helpers
    are the only code that calls the setters of the library.
    """

    config_entry: NilanConfigEntry
    client: ModbusTcpClient
    device: CTS700
    metadata: Metadata

    def __init__(
        self,
        hass: HomeAssistant,
        entry: NilanConfigEntry,
        client: ModbusTcpClient,
        device: CTS700,
        metadata: Metadata,
    ) -> None:
        """Initialize the coordinator for a connected controller."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=UPDATE_INTERVAL,
            request_refresh_debouncer=Debouncer(
                hass,
                LOGGER,
                cooldown=REFRESH_COOLDOWN,
                immediate=False,
            ),
        )
        self.client = client
        self.device = device
        self.metadata = metadata
        # Device identity; setup checked that it equals the config entry unique ID.
        self.mac_address = format_mac(metadata.mac_address)
        self.schedule_enabled: bool = entry.options.get(CONF_SCHEDULE, DEFAULT_SCHEDULE)
        self._resolver = TargetResolver()
        self._store: Store[dict[str, Any]] = Store(
            hass,
            STORAGE_VERSION,
            STORAGE_KEY.format(entry_id=entry.entry_id),
        )
        self._stored_snapshot: dict[str, Any] | None = None
        self._restore_attempted = False
        self._processed_minute: ControllerDateTime | None = None
        self._processed_schedule: WeekScheduleRecord | None = None
        self._last_controller_time: ControllerDateTime | None = None
        self._last_checkpoint: float | None = None
        self._active_warnings: set[str] = set()
        self._stopped = False
        self._stop_event_received = False

    @property
    def stop_event_received(self) -> bool:
        """Return whether the Home Assistant stop event has reached the coordinator."""
        return self._stop_event_received

    @property
    def active_warnings(self) -> frozenset[str]:
        """Return the keys of the warnings that are currently active."""
        return frozenset(self._active_warnings)

    @property
    def restore_attempted(self) -> bool:
        """Return whether a poll has evaluated the stored resolver snapshot."""
        return self._restore_attempted

    @property
    def stored_snapshot(self) -> dict[str, Any] | None:
        """Return the resolver snapshot last loaded from or saved to the store."""
        return self._stored_snapshot

    @override
    async def _async_setup(self) -> None:
        """Load the stored resolver snapshot once, before the first poll."""
        self._stored_snapshot = await self._store.async_load()

    @override
    async def _async_update_data(self) -> CTS700Data:
        """Poll the controller and resolve the displayed temperature targets."""
        try:
            return await self._async_poll()
        except NilanError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err

    async def _async_poll(self) -> CTS700Data:
        """Read readings, settings and, when needed, the active week program."""
        readings = await self.device.fetch_readings()
        self._last_controller_time = readings.controller_time
        self._update_warning(
            "filters",
            readings.inlet_filter is None or readings.outlet_filter is None,
            "Filter counters are unavailable or outside the supported time-based range.",
            "Filter counters returned to the supported time-based range.",
        )
        self._update_warning(
            "fan-output",
            readings.inlet_fan_output is None,
            "Inlet fan output is unavailable; reporting the user fan-speed target instead.",
            "Inlet fan output is available again.",
        )

        settings = await self.device.fetch_settings()
        user_targets = UserTargets(
            room_temperature=settings.room_temperature_setpoint,
            dhw_temperature=settings.dhw_temperature_setpoint,
        )
        working_mode = settings.system_working_mode
        self._update_warning(
            "working-mode",
            self.schedule_enabled and working_mode is None,
            "System working mode is unavailable; reporting user temperature targets instead of the week schedule.",
            "System working mode is available again.",
        )

        schedule: WeekScheduleRecord | None = None
        if self.schedule_enabled and working_mode is SystemWorkingMode.AUTO:
            targets = await self._async_resolve_scheduled_targets(
                readings.controller_time,
                user_targets,
            )
            schedule = self._processed_schedule
        elif self.schedule_enabled and working_mode is None:
            # An unreadable mode is not a confirmed change: show the user registers
            # for this poll, but keep the overrides and any stored snapshot, so the
            # next poll in Auto continues where the last one left off.
            targets = ResolvedTargets(
                room_temperature=user_targets.room_temperature,
                dhw_temperature=user_targets.dhw_temperature,
                room_source=TargetSource.USER,
                dhw_source=TargetSource.USER,
            )
        else:
            self._restore_attempted = True
            targets = self._resolver.use_user_targets(user_targets)

        await self._async_persist(readings.controller_time)
        return CTS700Data(
            readings=readings,
            settings=settings,
            targets=targets,
            schedule=schedule,
        )

    async def _async_resolve_scheduled_targets(
        self,
        now: ControllerDateTime,
        user_targets: UserTargets,
    ) -> ResolvedTargets:
        """Resolve the targets while the controller follows its week program."""
        # The week program has minute precision: read it once per controller minute.
        minute = replace(now, second=0)
        if minute != self._processed_minute:
            self._processed_schedule = await self.device.fetch_active_week_program(now)
            self._processed_minute = minute

        if not self._restore_attempted:
            restored = self._resolver.restore_snapshot(
                self._stored_snapshot,
                now,
                self._processed_schedule,
                user_targets,
            )
            if restored:
                LOGGER.debug("Restored recent temperature overrides")
            else:
                LOGGER.debug("No recent temperature overrides restored")
            self._restore_attempted = True

        return self._resolver.resolve_automatic_targets(
            user_targets,
            self._processed_schedule,
        )

    async def _async_persist(
        self,
        now: ControllerDateTime,
        *,
        force: bool = False,
    ) -> None:
        """Checkpoint the resolver snapshot in the store while an override is active."""
        snapshot = self._resolver.create_snapshot(now)
        if snapshot is None:
            # Keep a stored snapshot until a poll has evaluated it (Acc:536-542).
            if self._stored_snapshot is not None and self._restore_attempted:
                self._stored_snapshot = None
                await self._store.async_remove()
            return

        unchanged = snapshot_state_equal(self._stored_snapshot, snapshot)
        if unchanged and not force and not self._checkpoint_due():
            return
        self._stored_snapshot = snapshot
        self._last_checkpoint = time.monotonic()
        await self._store.async_save(snapshot)

    def _checkpoint_due(self) -> bool:
        """Return whether the periodic snapshot checkpoint is due."""
        if self._last_checkpoint is None:
            return True
        return time.monotonic() - self._last_checkpoint >= CHECKPOINT_INTERVAL

    def _update_warning(
        self,
        key: str,
        active: bool,
        warning: str,
        recovery: str,
    ) -> None:
        """Log a warning when a condition starts and a message when it clears."""
        if active and key not in self._active_warnings:
            self._active_warnings.add(key)
            LOGGER.warning(warning)
        elif not active and key in self._active_warnings:
            self._active_warnings.discard(key)
            LOGGER.info(recovery)

    async def async_stop(self) -> None:
        """Checkpoint the resolver snapshot and close the connection, once."""
        if self._stopped:
            return
        self._stopped = True
        try:
            if self._last_controller_time is not None:
                await self._async_persist(self._last_controller_time, force=True)
        finally:
            await self.client.close()

    async def async_handle_stop(self, event: Event) -> None:
        """Stop when Home Assistant stops, which does not unload config entries."""
        self._stop_event_received = True
        await self.async_stop()

    async def async_set_ventilation_paused(self, paused: bool) -> None:
        """Pause or resume ventilation, keeping the hot water pause bit."""
        pause = await self._async_write(self.device.set_ventilation_paused(paused))
        self._async_set_settings(replace(self.data.settings, pause=pause))
        await self.async_request_refresh()

    async def async_set_dhw_paused(self, paused: bool) -> None:
        """Pause or resume hot water production, keeping the ventilation pause bit."""
        pause = await self._async_write(self.device.set_dhw_paused(paused))
        self._async_set_settings(replace(self.data.settings, pause=pause))
        await self.async_request_refresh()

    async def async_set_ventilation_mode(self, mode: VentilationMode) -> None:
        """Set the forced ventilation mode."""
        written = await self._async_write(self.device.set_ventilation_mode(mode))
        self._async_set_settings(replace(self.data.settings, ventilation_mode=written))
        await self.async_request_refresh()

    async def async_set_fan_speed(self, percent: int) -> None:
        """Write the user fan speed target once; the read-back is never compared."""
        speed = await self._async_write(self.device.set_fan_speed(percent))
        self._async_set_settings(replace(self.data.settings, fan_speed=speed))
        await self.async_request_refresh()

    async def async_set_room_temperature(self, celsius: float) -> None:
        """Write the room temperature target and record it as a user override."""
        written = await self._async_write(
            self.device.set_room_temperature_setpoint(celsius),
        )
        # Record the override only after the controller accepted it (Acc:517-530).
        self._resolver.mark_user_override(TargetKind.ROOM, written)
        data = self.data
        settings = replace(data.settings, room_temperature_setpoint=written)
        targets = replace(
            data.targets,
            room_temperature=written,
            room_source=TargetSource.USER,
        )
        self.async_set_updated_data(replace(data, settings=settings, targets=targets))
        await self.async_request_refresh()

    async def async_set_dhw_temperature(self, celsius: float) -> None:
        """Write the hot water temperature target and record it as a user override."""
        written = await self._async_write(
            self.device.set_dhw_temperature_setpoint(celsius),
        )
        # Record the override only after the controller accepted it (Acc:517-530).
        self._resolver.mark_user_override(TargetKind.DHW, written)
        data = self.data
        settings = replace(data.settings, dhw_temperature_setpoint=written)
        targets = replace(
            data.targets,
            dhw_temperature=written,
            dhw_source=TargetSource.USER,
        )
        self.async_set_updated_data(replace(data, settings=settings, targets=targets))
        await self.async_request_refresh()

    async def async_reset_filter(self, *, inlet: bool) -> None:
        """Reset the elapsed-time counter of the inlet or the outlet filter."""
        if inlet:
            await self._async_write(self.device.reset_inlet_filter())
        else:
            await self._async_write(self.device.reset_outlet_filter())
        await self.async_request_refresh()

    async def _async_write[T](self, write: Awaitable[T]) -> T:
        """Await a library write and translate its errors for Home Assistant."""
        try:
            return await write
        except NilanValueError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="value_out_of_range",
            ) from err
        except NilanError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(err)},
            ) from err

    @callback
    def _async_set_settings(self, settings: Settings) -> None:
        """Publish settings patched with the value a write returned."""
        self.async_set_updated_data(replace(self.data, settings=settings))
