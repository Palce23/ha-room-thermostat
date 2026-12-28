"""Turns a calendar into the repeating week that Honeywell stores, and back."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

from ical.calendar import Calendar
from ical.event import Event
from ical.store import EventStore
from ical.types import Recur

from homeassistant.util import dt as dt_util

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
DAY = 24 * 60
MAX_CHANGES = 6  # Honeywell's limit of temperature changes a day.
STEP = 10  # Honeywell accepts times in steps of ten minutes.

# Monday to Sunday; each day is a list of ["HH:MM", temperature].
type Week = list[list[list[Any]]]


def _half(value: float) -> float:
    return round(value * 2) / 2


def _minutes(value: date | datetime, first: date) -> int:
    """Return wall-clock minutes since the first day, in steps of ten."""
    if isinstance(value, datetime):
        value = dt_util.as_local(value)
        minutes = (value.date() - first).days * DAY + value.hour * 60 + value.minute
        return (minutes + STEP // 2) // STEP * STEP
    return (value - first).days * DAY


def build_week(calendar: Calendar, first: date, comfort: float, economy: float) -> Week:
    """Return the seven days from first, using the same rules as live control."""
    from .controller import temperature_from_title  # noqa: PLC0415

    zone = dt_util.get_default_time_zone()
    start = datetime.combine(first, time(), zone)
    end = datetime.combine(first + timedelta(days=7), time(), zone)
    blocks = []
    for event in calendar.timeline_tz(zone).overlapping(start, end):
        title = temperature_from_title(event.summary)
        blocks.append(
            (
                _minutes(event.start, first),
                _minutes(event.end, first),
                _half(comfort if title is None else title),
            )
        )

    def at(minute: int) -> float:
        now = [block for block in blocks if block[0] <= minute < block[1]]
        return max(now, key=lambda block: block[0])[2] if now else _half(economy)

    edges = {edge for block in blocks for edge in block[:2]}
    days = []
    for number in range(7):
        begin = number * DAY
        inside = sorted({begin} | {e for e in edges if begin < e < begin + DAY})
        points: list[list[Any]] = []
        for minute in inside:
            temperature = at(minute)
            if not points or points[-1][1] != temperature:
                clock = minute - begin
                points.append([f"{clock // 60:02}:{clock % 60:02}", temperature])
        days.append(points)
    # A midnight entry that changes nothing would use up one of the daily changes.
    last = [points[-1][1] for points in days]
    for number, points in enumerate(days):
        if len(points) > 1 and points[0][1] == last[number - 1]:
            del points[0]
    week: Week = [[] for _ in DAYS]
    for number, points in enumerate(days):
        week[(first.weekday() + number) % 7] = points
    return week


def to_honeywell(week: Week) -> list[dict[str, Any]]:
    """Return the week in the form the evohome library uploads."""
    return [
        {
            "day_of_week": day,
            "switchpoints": [
                {"heat_setpoint": temperature, "time_of_day": f"{clock}:00"}
                for clock, temperature in points
            ],
        }
        for day, points in zip(DAYS, week, strict=True)
    ]


def from_honeywell(schedule: list[dict[str, Any]]) -> Week:
    """Return a downloaded schedule as a week."""
    week: Week = [[] for _ in DAYS]
    for day in schedule:
        week[DAYS.index(day["day_of_week"].capitalize())] = [
            [point["time_of_day"][:5], float(point["heat_setpoint"])]
            for point in sorted(day["switchpoints"], key=lambda p: p["time_of_day"])
        ]
    return week


def fill_calendar(
    calendar: Calendar, week: Week, first: date, *, summer: bool, title: str | None = None
) -> float | None:
    """Add a downloaded week as weekly events; return its economy temperature.

    The economy temperature needs no event: it is the lowest one in winter, and the
    highest one in summer. With a title, only the times are copied, so the events use
    the comfort temperature of the season they are copied to.
    """
    points = [
        (number * DAY + int(clock[:2]) * 60 + int(clock[3:]), _half(temperature))
        for number, day in enumerate(week)
        for clock, temperature in day
    ]
    if not points:
        return None
    economy = (max if summer else min)(temperature for _, temperature in points)
    blocks: dict[tuple[int, int, float], list[int]] = {}
    for number in range(7):
        begin, end = number * DAY, (number + 1) * DAY
        before = [t for minute, t in points if minute <= begin]
        current = before[-1] if before else points[-1][1]
        edges = [(begin, current)] + [p for p in points if begin < p[0] < end]
        for index, (minute, temperature) in enumerate(edges):
            until = edges[index + 1][0] if index + 1 < len(edges) else end
            if temperature != economy:
                blocks.setdefault(
                    (minute - begin, until - begin, temperature), []
                ).append(number)
    monday = first - timedelta(days=first.weekday())
    store = EventStore(calendar)
    for (begin, end, temperature), days in blocks.items():
        midnight = datetime.combine(monday + timedelta(days=days[0]), time())
        by_day = ",".join(DAYS[number][:2].upper() for number in days)
        store.add(
            Event(
                summary=title or f"{temperature:g}",
                start=midnight + timedelta(minutes=begin),
                end=midnight + timedelta(minutes=end),
                rrule=Recur.from_rrule(f"FREQ=WEEKLY;BYDAY={by_day}"),
            )
        )
    return economy
