"""Works out what each room should be, and tells its thermostat."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, time, timedelta
import logging
import re
from typing import Any

from ical.calendar import Calendar
from ical.calendar_stream import IcsCalendarStream
from ical.event import Event

from homeassistant.components.climate import PRESET_NONE
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CAL_HOLIDAY,
    CALENDARS,
    CONF_SEASON,
    CONF_THERMOSTAT,
    DEFAULT_TEMPS,
    DOMAIN,
    HOLIDAY,
    MANUAL,
    MAX_TEMP,
    MIN_TEMP,
    OFF,
    SCHEDULE,
    SUBENTRY_ROOM,
)
from .honeywell_week import FOLLOW, WAIT, HoneywellWeek

_LOGGER = logging.getLogger(__name__)

RETRY_AFTER = timedelta(minutes=5)
# Cloud thermostats can take several minutes to report a change.
CONFIRM_WITHIN = timedelta(minutes=10)
CHECK_EVERY_MINUTES = 30
_HOLD_PRESET = re.compile(r"^(permanent[_ ]?hold|hold)$", re.IGNORECASE)
_TITLE_TEMP = re.compile(r"^\s*(\d{1,2}(?:[.,]\d+)?)\s*°?\s*c?\s*$", re.IGNORECASE)


def temperature_from_title(title: str | None) -> float | None:
    """Return the temperature if the whole event title is one, such as "21.5"."""
    if not (match := _TITLE_TEMP.match(title or "")):
        return None
    value = float(match[1].replace(",", "."))
    return value if MIN_TEMP <= value <= MAX_TEMP else None


class RoomCalendar:
    """A calendar kept in the integration's own storage."""

    def __init__(self, ics: str | None) -> None:
        """Keep the text; it is parsed by load, outside the event loop."""
        self._ics = ics
        self.calendar = Calendar()
        self.lock = asyncio.Lock()

    def load(self) -> None:
        """Parse the saved calendar."""
        if self._ics:
            self.calendar = IcsCalendarStream.calendar_from_ics(self._ics)

    def dump(self) -> str:
        """Return the calendar as text."""
        return IcsCalendarStream.calendar_to_ics(self.calendar)

    def active(self, now: datetime) -> Event | None:
        """Return the event happening now; the last one to start wins."""
        events = self.calendar.timeline_tz(now.tzinfo).overlapping(
            now, now + timedelta(seconds=1)
        )
        return max(events, key=lambda event: event.start_datetime, default=None)


class House:
    """Shared season, saved settings and all rooms."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize."""
        self.hass = hass
        self.entry = entry
        self._store: Store[dict[str, Any]] = Store(hass, 1, DOMAIN)
        self._data: dict[str, Any] = {}
        self.rooms: dict[str, Room] = {}
        self.device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="House",
            manufacturer="Honeywell TCC seasons",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_load(self) -> None:
        """Load saved settings and create the rooms."""
        self._data = await self._store.async_load() or {}
        self._data.setdefault("season", self.entry.data[CONF_SEASON])
        saved = self._data.setdefault("rooms", {})
        rooms = {
            key: sub
            for key, sub in self.entry.subentries.items()
            if sub.subentry_type == SUBENTRY_ROOM
        }
        for gone in set(saved) - set(rooms):
            del saved[gone]
        for key, sub in rooms.items():
            room = Room(self, sub, saved.setdefault(key, {}))
            for calendar in room.calendars.values():
                await self.hass.async_add_executor_job(calendar.load)
            self.rooms[key] = room
        await self.async_save()

    async def async_save(self) -> None:
        """Save at once: after a power cut the season must still be right."""
        await self._store.async_save(self._data)

    async def async_remove(self) -> None:
        """Delete saved settings."""
        await self._store.async_remove()

    @callback
    def async_start(self) -> None:
        """Start controlling the thermostats."""
        for room in self.rooms.values():
            room.async_start()

    @property
    def season(self) -> str:
        """Return the season the heating/cooling switch is set to."""
        return self._data["season"]

    async def async_set_season(self, season: str) -> None:
        """Change the season for every room."""
        self._data["season"] = season
        await self.async_save()
        await asyncio.gather(*(room.async_update() for room in self.rooms.values()))


class Room:
    """One room and its thermostat."""

    def __init__(
        self, house: House, subentry: ConfigSubentry, data: dict[str, Any]
    ) -> None:
        """Initialize."""
        self.hass = house.hass
        self.house = house
        self.id = subentry.subentry_id
        self.name = subentry.title
        self.thermostat: str = subentry.data[CONF_THERMOSTAT]
        self._data = data
        data.setdefault("mode", SCHEDULE)
        data.setdefault("undo_manual", False)
        data["temps"] = DEFAULT_TEMPS | data.get("temps", {})
        saved_calendars = data.setdefault("calendars", {})
        self.calendars = {
            key: RoomCalendar(saved_calendars.get(key)) for key in CALENDARS
        }
        self.honeywell = HoneywellWeek(self, data.setdefault("honeywell", {}))
        self._follow = False
        self.wanted: float | None = None
        self.effective_mode: str | None = None
        self._plan: tuple | None = None
        self._applied: tuple | None = None
        self._retry_at: datetime | None = None
        self._applied_at: datetime | None = None
        self._confirmed = False
        self._lock = asyncio.Lock()
        self._listeners: list[Callable[[], None]] = []
        self.device_info = DeviceInfo(
            identifiers={(DOMAIN, self.id)},
            name=self.name,
            manufacturer="Honeywell TCC seasons",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def mode(self) -> str:
        """Return the selected mode."""
        return self._data["mode"]

    @property
    def manual_until(self) -> datetime | None:
        """Return when the manual temperature ends."""
        if self.mode != MANUAL or not (manual := self._data.get("manual")):
            return None
        return dt_util.parse_datetime(manual["until"])

    @property
    def undo_manual(self) -> bool:
        """Return whether manual changes are put back."""
        return self._data["undo_manual"]

    @property
    def temps(self) -> dict[str, float]:
        """Return the room's temperatures."""
        return self._data["temps"]

    async def async_set(self, key: str, value: Any) -> None:
        """Change a setting and act on it."""
        self._data[key] = value
        await self.house.async_save()
        await self.async_update()

    async def async_set_manual(
        self, temperature: float, until: time | timedelta
    ) -> None:
        """Hold a temperature until a time of day, whatever the calendar says."""
        now = dt_util.now()
        if isinstance(until, timedelta):
            end = dt_util.as_local(dt_util.utcnow() + until).replace(second=0, microsecond=0)
        else:
            end = datetime.combine(now.date(), until, now.tzinfo)
            if end <= now:
                end = datetime.combine(now.date() + timedelta(days=1), until, now.tzinfo)
        # Afterwards the room goes back to what it was doing before.
        then = self._data["manual"]["then"] if self.mode == MANUAL else self.mode
        self._data["manual"] = {
            "temperature": round(temperature * 2) / 2,
            "until": dt_util.as_utc(end).isoformat(),
            "then": then,
        }
        await self.async_set("mode", MANUAL)

    async def _async_end_manual(self) -> None:
        """Go back to the earlier mode once the manual time is over."""
        if self.mode != MANUAL:
            return
        until = self.manual_until
        if until is None or dt_util.utcnow() >= until:
            self._data["mode"] = (self._data.get("manual") or {}).get("then", SCHEDULE)
            await self.house.async_save()

    async def async_set_temp(self, key: str, value: float) -> None:
        """Change one of the temperatures."""
        self.honeywell.edited()
        await self.async_set("temps", self.temps | {key: value})

    async def async_calendar_changed(self, key: str) -> None:
        """Act on an edited calendar."""
        self.honeywell.edited()
        await self.async_store_calendar(key)
        await self.async_update()

    async def async_store_calendar(self, key: str) -> None:
        """Save a calendar."""
        self._data["calendars"][key] = await self.hass.async_add_executor_job(
            self.calendars[key].dump
        )
        await self.house.async_save()

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call listener whenever the plan changes."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    @callback
    def async_start(self) -> None:
        """Follow the clock and the thermostat."""
        entry = self.house.entry
        entry.async_on_unload(
            async_track_time_change(self.hass, self._async_minute, second=0)
        )
        entry.async_on_unload(
            async_track_state_change_event(
                self.hass, self.thermostat, self._async_thermostat_changed
            )
        )
        entry.async_create_task(self.hass, self.async_update())

    async def _async_minute(self, now: datetime) -> None:
        await self.async_update(check=now.minute % CHECK_EVERY_MINUTES == 0)

    @callback
    def _async_thermostat_changed(self, event: Any) -> None:
        """Apply the plan when the thermostat comes back."""
        old, new = event.data["old_state"], event.data["new_state"]
        gone = (None, STATE_UNAVAILABLE, STATE_UNKNOWN)
        if (old.state if old else None) in gone and new and new.state not in gone:
            self._applied = None
            self.house.entry.async_create_task(self.hass, self.async_update())
        elif new and not self._drifted(new.attributes):
            self._confirmed = True

    async def _async_active(self, key: str, now: datetime) -> Event | None:
        calendar = self.calendars[key]
        async with calendar.lock:
            return await self.hass.async_add_executor_job(calendar.active, now)

    async def _async_plan(self) -> tuple[tuple, str, float]:
        """Return an identity for the current plan, the mode and the temperature."""
        now = dt_util.now()
        season = self.house.season.lower()
        mode = self.mode
        if mode == SCHEDULE and await self._async_active(CAL_HOLIDAY, now):
            mode = HOLIDAY
        block = None
        if mode == SCHEDULE:
            event = await self._async_active(season, now)
            if event:
                wanted = temperature_from_title(event.summary)
                if wanted is None:
                    wanted = self.temps[f"{season}_comfort"]
                block = (event.uid, str(event.start))
            else:
                wanted = self.temps[f"{season}_economy"]
        elif mode == MANUAL:
            manual = self._data["manual"]
            block = manual["until"]
            wanted = manual["temperature"]
        else:
            wanted = self.temps[f"{season}_{mode.lower()}"]
        return (season, mode, block, wanted), mode, wanted

    async def async_update(self, check: bool = False) -> None:
        """Work out the plan and apply it if it changed."""
        async with self._lock:
            await self._async_end_manual()
            # The calendar is sent even while the room is off, ready for later.
            control = await self.honeywell.async_sync()
            plan, self.effective_mode, self.wanted = await self._async_plan()
            self._follow = control == FOLLOW and self.effective_mode == SCHEDULE
            if self._follow:
                # Honeywell makes the changes within the week.
                plan = (plan[0], SCHEDULE, FOLLOW)
            if plan != self._plan:
                self._plan = plan
                self._retry_at = None
            for listener in list(self._listeners):
                listener()
            if control == WAIT and self.effective_mode == SCHEDULE:
                return

            state = self.hass.states.get(self.thermostat)
            if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                return
            now = dt_util.utcnow()
            if self._applied == plan and not self._confirmed:
                # Some integrations only log a failed command, so look at the result.
                if not self._drifted(state.attributes):
                    self._confirmed = True
                elif self._applied_at and now - self._applied_at >= CONFIRM_WITHIN:
                    _LOGGER.warning(
                        "%s did not reach %s, sending it again",
                        self.thermostat,
                        self.wanted,
                    )
                    self._applied = None
            if self._applied == plan and not (
                check
                and (self.undo_manual or self.effective_mode == OFF)
                and self._drifted(state.attributes)
            ):
                return
            if self._retry_at and now < self._retry_at:
                return
            self._confirmed = False
            self._applied_at = now
            try:
                await self._async_apply(self.wanted)
            except (HomeAssistantError, ValueError, TimeoutError) as err:
                self._retry_at = now + RETRY_AFTER
                _LOGGER.warning(
                    "Could not set %s to %s, trying again in 5 minutes: %s",
                    self.thermostat,
                    self.wanted,
                    err,
                )
                return
            self._applied = plan
            self._retry_at = None

    def _limited(self, wanted: float, attributes: Any) -> float:
        """Keep the temperature within the thermostat's own limits."""
        low = float(attributes.get("min_temp") or MIN_TEMP)
        high = float(attributes.get("max_temp") or MAX_TEMP)
        return min(max(wanted, low), high)

    def _drifted(self, attributes: Any) -> bool:
        if self._follow:
            return attributes.get("preset_mode") != PRESET_NONE
        current = attributes.get("temperature")
        return (
            current is None
            or self.wanted is None
            or abs(float(current) - self._limited(self.wanted, attributes)) > 0.5
        )

    async def _async_apply(self, wanted: float) -> None:
        """Send the temperature so that it holds until the plan changes.

        The thermostat stays in heat all year: heating/cooling changeover is done
        electrically, so only the target temperature differs between seasons.
        """
        if self._follow:
            state = self.hass.states.get(self.thermostat)
            if state and state.attributes.get("preset_mode") != PRESET_NONE:
                await self._async_call(
                    "climate", "set_preset_mode", preset_mode=PRESET_NONE
                )
            return
        entity = er.async_get(self.hass).async_get(self.thermostat)
        if entity and entity.platform == "evohome":
            # A plain temperature change would end at the next scheduled change.
            timed = {}
            if until := self.manual_until:
                # Honeywell ends it too, in case Home Assistant is off by then.
                left = int((until - dt_util.utcnow()).total_seconds())
                timed["duration"] = {"seconds": max(left, 1)}
            await self._async_call(
                "evohome", "set_zone_override", setpoint=wanted, **timed
            )
            return
        state = self.hass.states.get(self.thermostat)
        attributes = state.attributes if state else {}
        if state and state.state != "heat" and "heat" in attributes.get("hvac_modes", ()):
            await self._async_call("climate", "set_hvac_mode", hvac_mode="heat")
        for preset in attributes.get("preset_modes") or ():
            if _HOLD_PRESET.match(preset):
                if attributes.get("preset_mode") != preset:
                    await self._async_call(
                        "climate", "set_preset_mode", preset_mode=preset
                    )
                break
        await self._async_call(
            "climate", "set_temperature", temperature=self._limited(wanted, attributes)
        )

    async def _async_call(self, domain: str, service: str, **data: Any) -> None:
        await self.hass.services.async_call(
            domain, service, {"entity_id": self.thermostat, **data}, blocking=True
        )
