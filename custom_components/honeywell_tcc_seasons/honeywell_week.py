"""Keeps a room's weekly schedule in the Honeywell account up to date."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from functools import partial
import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util, slugify

from .const import SUMMER, WINTER
from .week import MAX_CHANGES, Week, build_week, fill_calendar, from_honeywell, to_honeywell

if TYPE_CHECKING:
    from .controller import Room

_LOGGER = logging.getLogger(__name__)

SETTLE = timedelta(seconds=50)
CHECK_AFTER = timedelta(minutes=2)
RETRY_AFTER = timedelta(minutes=5)

SENT = "Sent"
SENDING = "Sending"
PROBLEM = "Problem"
UNSUPPORTED = "Not supported"

FOLLOW = "follow"  # Honeywell has the right week: let the thermostat follow it.
LIVE = "live"  # It does not: Home Assistant sends each change itself.
WAIT = "wait"  # Nothing should be sent yet.


class HoneywellWeek:
    """Uploads the season's week, and checks that it arrived."""

    def __init__(self, room: Room, data: dict[str, Any]) -> None:
        """Initialize. Data is saved by the house."""
        self._room = room
        self._data = data
        data.setdefault("copied_both", False)
        data.setdefault("sent", None)
        data.setdefault("checked", False)
        data.setdefault("sent_at", None)
        self.problem: str | None = None
        self.supported = False
        self.limit = MAX_CHANGES
        self._week: Week | None = None
        self._week_key: tuple[date, str] | None = None
        self._edited_at: datetime | None = None
        self._retry_at: datetime | None = None
        self._check_at: datetime | None = None

    @property
    def status(self) -> str:
        """Return the state shown to the user."""
        if self.problem:
            return PROBLEM
        if not self.supported:
            return UNSUPPORTED
        return SENT if self._data["checked"] and self._data["sent"] == self._week else SENDING

    @property
    def sent_at(self) -> str | None:
        """Return when the week was last uploaded."""
        return self._data["sent_at"]

    def edited(self) -> None:
        """Rebuild the week, once the user has stopped editing."""
        self._week_key = None
        self._edited_at = dt_util.utcnow()

    def _zone(self) -> Any:
        """Return the evohome library's zone, or None for other thermostats."""
        hass = self._room.hass
        entity = er.async_get(hass).async_get(self._room.thermostat)
        evohome = hass.data.get("evohome")
        if entity is None or entity.platform != "evohome" or evohome is None:
            return None
        for zone in evohome.tcs.zones:
            if entity.unique_id in (zone.id, f"{zone.id}z") and hasattr(zone, "set_schedule"):
                return zone if zone.schedule_capabilities else None
        return None

    async def async_sync(self) -> str:
        """Bring Honeywell up to date and say how the room should be controlled."""
        zone = self._zone()
        self.supported = zone is not None
        if zone is None:
            return LIVE
        self.limit = zone.schedule_capabilities.get("max_switchpoints_per_day", MAX_CHANGES)
        import evohomeasync2 as ec2  # noqa: PLC0415

        now = dt_util.utcnow()
        waiting = self._retry_at is not None and now < self._retry_at
        try:
            if not self._data["copied_both"]:
                if waiting:
                    return WAIT
                await self._async_copy(zone)
            await self._async_build()
            assert self._week is not None
            if self._data["sent"] != self._week:
                if self._edited_at and now - self._edited_at < SETTLE:
                    return WAIT
                if waiting:
                    return LIVE
                # Edits are refused above the limit, but changing the comfort or
                # economy temperature can still split a day into more changes.
                if (most := max(len(day) for day in self._week)) > self.limit:
                    self.problem = (
                        f"A day has {most} temperature changes and Honeywell allows"
                        f" {self.limit}, so Home Assistant controls this room itself"
                    )
                    return LIVE
                await zone.set_schedule(to_honeywell(self._week))
                self._data.update(
                    sent=self._week, checked=False, sent_at=now.isoformat()
                )
                self._check_at = now + CHECK_AFTER
                await self._room.house.async_save()
            elif not self._data["checked"] and not waiting:
                if self._check_at is None or now >= self._check_at:
                    if from_honeywell(await zone.get_schedule()) != self._week:
                        self._data["sent"] = None
                        self._fail("Honeywell did not keep the calendar", now)
                        return LIVE
                    self._data["checked"] = True
                    await self._room.house.async_save()
        except (ec2.EvohomeError, TimeoutError, KeyError, ValueError) as err:
            self._fail(f"Honeywell could not be updated: {err}", now)
            if not self._data["copied_both"]:
                return WAIT
            return FOLLOW if self._data["sent"] == self._week else LIVE
        if not waiting:
            self.problem = None
            self._retry_at = None
        return FOLLOW

    def _fail(self, problem: str, now: datetime) -> None:
        self.problem = problem
        self._retry_at = now + RETRY_AFTER
        _LOGGER.warning("%s: %s; trying again in 5 minutes", self._room.name, problem)

    async def _async_build(self) -> None:
        """Build the coming seven days; one-off events are included on their day."""
        room = self._room
        today = dt_util.now().date()
        season = room.house.season.lower()
        if self._week_key == (today, season):
            return
        calendar = room.calendars[season]
        async with calendar.lock:
            self._week = await room.hass.async_add_executor_job(
                build_week,
                calendar.calendar,
                today,
                room.temps[f"{season}_comfort"],
                room.temps[f"{season}_economy"],
            )
        self._week_key = (today, season)

    async def _async_copy(self, zone: Any) -> None:
        """Back up the existing Honeywell schedule and start both calendars from it."""
        import evohomeasync2 as ec2  # noqa: PLC0415

        # Named differently across versions of the library.
        missing = getattr(ec2, "InvalidGetScheduleError", None) or getattr(
            ec2, "InvalidScheduleError"
        )
        try:
            schedule = await zone.get_schedule()
        except missing:
            schedule = []
        room = self._room
        hass = room.hass
        path = Path(
            hass.config.path("honeywell_tcc_seasons_backup", f"{slugify(zone.name)}_{zone.id}.json")
        )

        def back_up() -> None:
            if schedule and not path.exists():
                path.parent.mkdir(exist_ok=True)
                path.write_text(json.dumps(schedule, indent=2), encoding="utf-8")

        try:
            await hass.async_add_executor_job(back_up)
        except OSError as err:
            raise ValueError(f"the backup could not be saved: {err}") from err
        current = room.house.season.lower()
        for season in (WINTER.lower(), SUMMER.lower()) if schedule else ():
            calendar = room.calendars[season]
            async with calendar.lock:
                if calendar.calendar.events:
                    continue
                # The other season gets the same times with its own temperatures.
                fill = partial(
                    fill_calendar,
                    calendar.calendar,
                    from_honeywell(schedule),
                    dt_util.now().date(),
                    summer=current == SUMMER.lower(),
                    title=None if season == current else "Comfort",
                )
                economy = await hass.async_add_executor_job(fill)
            if economy is not None and season == current:
                room.temps[f"{season}_economy"] = economy
            await room.async_store_calendar(season)
        self._week_key = None
        self._data["copied_both"] = True
        await room.house.async_save()
