"""Winter, summer and holiday calendars for each room."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

from ical.event import Event
from ical.exceptions import CalendarParseError
from ical.store import EventStore, EventStoreError
from ical.types import Range, Recur

from homeassistant.components.calendar import (
    CalendarEntity,
    CalendarEntityFeature,
    CalendarEvent,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import RoomThermostatConfigEntry
from .const import CALENDARS
from .controller import Room
from .entity import RoomEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RoomThermostatConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up calendars."""
    for key, room in entry.runtime_data.rooms.items():
        async_add_entities(
            [RoomCalendarEntity(room, cal) for cal in CALENDARS],
            True,
            config_subentry_id=key,
        )


class RoomCalendarEntity(RoomEntity, CalendarEntity):
    """A calendar that can be edited in Home Assistant."""

    _attr_supported_features = (
        CalendarEntityFeature.CREATE_EVENT
        | CalendarEntityFeature.DELETE_EVENT
        | CalendarEntityFeature.UPDATE_EVENT
    )

    def __init__(self, room: Room, key: str) -> None:
        """Initialize."""
        super().__init__(room, f"calendar_{key}", CALENDARS[key])
        self._key = key
        self._calendar = room.calendars[key]
        self._event: CalendarEvent | None = None

    def _async_plan_changed(self) -> None:
        """Do nothing: calendars refresh themselves."""

    @property
    def event(self) -> CalendarEvent | None:
        """Return the current or next event."""
        return self._event

    async def async_update(self) -> None:
        """Find the current or next event."""

        def next_event() -> Event | None:
            now = dt_util.now()
            timeline = self._calendar.calendar.timeline_tz(now.tzinfo)
            return next(iter(timeline.active_after(now)), None)

        async with self._calendar.lock:
            event = await self.hass.async_add_executor_job(next_event)
        self._event = _to_ha(event) if event else None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        """Return the events in a period."""

        def in_range() -> list[CalendarEvent]:
            timeline = self._calendar.calendar.timeline_tz(start_date.tzinfo)
            return [_to_ha(ev) for ev in timeline.overlapping(start_date, end_date)]

        async with self._calendar.lock:
            return await hass.async_add_executor_job(in_range)

    async def _async_edit(self, edit: Callable[[EventStore], Any]) -> None:
        async with self._calendar.lock:
            try:
                await self.hass.async_add_executor_job(
                    lambda: edit(EventStore(self._calendar.calendar))
                )
            except EventStoreError as err:
                raise HomeAssistantError(f"Could not change the calendar: {err}") from err
        await self.room.async_calendar_changed(self._key)
        await self.async_update_ha_state(force_refresh=True)

    async def async_create_event(self, **kwargs: Any) -> None:
        """Add an event."""
        event = _from_ha(kwargs)
        await self._async_edit(lambda store: store.add(event))

    async def async_delete_event(
        self,
        uid: str,
        recurrence_id: str | None = None,
        recurrence_range: str | None = None,
    ) -> None:
        """Delete an event."""
        await self._async_edit(
            lambda store: store.delete(
                uid,
                recurrence_id=recurrence_id,
                recurrence_range=_range(recurrence_range),
            )
        )

    async def async_update_event(
        self,
        uid: str,
        event: dict[str, Any],
        recurrence_id: str | None = None,
        recurrence_range: str | None = None,
    ) -> None:
        """Change an event."""
        new = _from_ha(event)
        await self._async_edit(
            lambda store: store.edit(
                uid,
                new,
                recurrence_id=recurrence_id,
                recurrence_range=_range(recurrence_range),
            )
        )


def _range(value: str | None) -> Range:
    return Range.THIS_AND_FUTURE if value == Range.THIS_AND_FUTURE else Range.NONE


def _floating(value: Any) -> Any:
    """Store local times without a time zone, so blocks follow daylight saving."""
    if isinstance(value, datetime) and value.tzinfo is not None:
        return dt_util.as_local(value).replace(tzinfo=None)
    return value


def _from_ha(data: dict[str, Any]) -> Event:
    data = {key: _floating(value) for key, value in data.items()}
    try:
        if rrule := data.get("rrule"):
            data["rrule"] = Recur.from_rrule(rrule)
            data["rrule"].until = _floating(data["rrule"].until)
        return Event(**data)
    except (CalendarParseError, ValueError) as err:
        raise HomeAssistantError(f"This event is not valid: {err}") from err


def _to_ha(event: Event) -> CalendarEvent:
    start: date | datetime = event.start
    end: date | datetime = event.end
    if isinstance(start, datetime) and isinstance(end, datetime):
        start, end = dt_util.as_local(start), dt_util.as_local(end)
        if end <= start:
            end = start + timedelta(minutes=30)
    elif end <= start:
        end = start + timedelta(days=1)
    return CalendarEvent(
        summary=event.summary or "",
        start=start,
        end=end,
        description=event.description,
        uid=event.uid,
        rrule=event.rrule.as_rrule_str() if event.rrule else None,
        recurrence_id=event.recurrence_id,
        location=event.location,
    )
