"""Tests for the calendar that is written to the Honeywell account."""

from datetime import date, datetime, timedelta
import json
from pathlib import Path
import shutil

from ical.calendar import Calendar
from ical.types import Recur
from ical.store import EventStore
from ical.event import Event
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from homeassistant.util import dt as dt_util

from custom_components.honeywell_tcc_seasons.week import (
    build_week,
    fill_calendar,
    from_honeywell,
    to_honeywell,
)

from .test_account import cloud, europe, finish, load, select  # noqa: F401

FLAT = [["00:00", 16.0]]


@pytest.fixture(autouse=True)
def clean_backup(hass):
    path = Path(hass.config.path("honeywell_tcc_seasons_backup"))
    shutil.rmtree(path, ignore_errors=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)


def test_copy_and_build_again():
    """A copied Honeywell week builds back to itself, whichever day it is."""
    week = from_honeywell([
        {"day_of_week": day, "switchpoints": [
            {"heat_setpoint": 20.0, "time_of_day": "06:30:00"},
            {"heat_setpoint": 16.0, "time_of_day": "08:00:00"},
            {"heat_setpoint": 21.5, "time_of_day": "17:10:00"},
            {"heat_setpoint": 17.0 if day == "Friday" else 16.0, "time_of_day": "23:00:00"},
        ]}
        for day in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
    ])
    calendar = Calendar()
    assert fill_calendar(calendar, week, date(2026, 1, 14), summer=False) == 16
    for offset in range(8):
        assert build_week(calendar, date(2026, 1, 14) + timedelta(days=offset), 20, 16) == week
    assert from_honeywell(to_honeywell(week)) == week


def test_summer_schedule():
    """In summer the highest temperature is the economy one."""
    week = [[["08:00", 24.0], ["20:00", 27.0]] for _ in range(7)]
    summer, winter = Calendar(), Calendar()
    first = date(2026, 7, 15)
    assert fill_calendar(summer, week, first, summer=True) == 27
    assert build_week(summer, first, 24, 27) == week
    fill_calendar(winter, week, first, summer=True, title="Comfort")
    assert build_week(winter, first, 20, 16) == [[["08:00", 20], ["20:00", 16]] for _ in range(7)]


async def tick(hass, freezer, minutes):
    freezer.tick(timedelta(minutes=minutes))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done(wait_background_tasks=True)


@pytest.fixture
async def kitchen(hass, cloud):  # noqa: F811
    """A signed-in house with the kitchen as its only room."""
    await finish(hass, await europe(hass), thermostats=["climate.kitchen"])
    return lambda: [body["dailySchedules"] for url, body in cloud.puts if "3432578/schedule" in url]


def status(hass):
    return hass.states.get("sensor.kitchen_honeywell_calendar").state


async def add(hass, calendar, summary, start, end):
    await hass.services.async_call("calendar", "create_event", {"entity_id": f"calendar.kitchen_{calendar}", "summary": summary, "start_date_time": start, "end_date_time": end}, blocking=True)


async def test_existing_schedule_is_copied_and_backed_up(hass, kitchen, clean_backup):
    (backup,) = clean_backup.iterdir()
    assert len(json.loads(backup.read_text())) == 7
    today = dt_util.now().date()
    events = await hass.data["calendar"].get_entity("calendar.kitchen_winter_schedule").async_get_events(
        hass, dt_util.start_of_local_day(today), dt_util.start_of_local_day(today + timedelta(days=7)))
    assert events and all(event.rrule for event in events)
    # What is uploaded matches the original, in the half degrees Honeywell takes.
    original = load("schedule_zone")["dailySchedules"]
    monday = [(p["timeOfDay"], round(p["heatSetpoint"] * 2) / 2) for p in original[0]["switchpoints"]]
    assert [(p["timeOfDay"], p["heatSetpoint"]) for p in kitchen()[-1][0]["switchpoints"]] == monday


async def test_both_seasons_are_copied(hass, kitchen, freezer):
    """Summer gets the winter times, with summer temperatures."""
    winter = kitchen()[-1]
    await select(hass, "house_season", "Summer")
    summer = kitchen()[-1]
    for cold, warm in zip(winter, summer, strict=True):
        assert [p["timeOfDay"] for p in warm["switchpoints"]] == [p["timeOfDay"] for p in cold["switchpoints"]]
        assert [p["heatSetpoint"] for p in warm["switchpoints"]] == [
            27 if p["heatSetpoint"] == 16 else 24 for p in cold["switchpoints"]
        ]
    count = len(kitchen())
    await hass.services.async_call("number", "set_value", {"entity_id": "number.kitchen_summer_comfort", "value": 23}, blocking=True)
    await tick(hass, freezer, 1)
    assert len(kitchen()) == count + 1
    assert {p["heatSetpoint"] for day in kitchen()[-1] for p in day["switchpoints"]} == {23, 27}


async def test_season_uploads_calendar_and_follows_it(hass, cloud, kitchen, freezer):  # noqa: F811
    first = len(kitchen())
    tomorrow = dt_util.now().date() + timedelta(days=1)
    await add(hass, "summer_schedule", "22", f"{tomorrow} 12:00:00", f"{tomorrow} 20:00:00")
    assert len(kitchen()) == first
    await tick(hass, freezer, 1)
    assert len(kitchen()) == first  # it is still winter
    cloud.puts.clear()
    await select(hass, "house_season", "Summer")
    (week,) = kitchen()
    day = week[tomorrow.weekday()]
    points = [(p["timeOfDay"], p["heatSetpoint"]) for p in day["switchpoints"]]
    assert ("12:00:00", 22) in points and ("20:00:00", 27) in points
    assert not [url for url, _ in cloud.puts if "heatSetpoint" in url and "3432578" in url and _["setpointMode"] == "PermanentOverride"]
    assert status(hass) == "Sending"
    await tick(hass, freezer, 3)
    assert status(hass) == "Sent"
    await tick(hass, freezer, 30)
    assert len(kitchen()) == 1


async def test_edits_are_sent_together(hass, kitchen, freezer):
    count = len(kitchen())
    tomorrow = dt_util.now().date() + timedelta(days=1)
    for hour in (1, 2):
        await add(hass, "winter_schedule", "23", f"{tomorrow} 0{hour}:00:00", f"{tomorrow} 0{hour + 1}:00:00")
    assert len(kitchen()) == count
    await tick(hass, freezer, 1)
    assert len(kitchen()) == count + 1


async def test_refused_upload_falls_back(hass, cloud, kitchen, freezer):  # noqa: F811
    """The winter week must not run in summer, so the room is held directly."""
    cloud.refuse = True
    cloud.puts.clear()
    await select(hass, "house_season", "Summer")
    assert status(hass) == "Problem"
    held = [body for url, body in cloud.puts if "3432578/heatSetpoint" in url]
    assert held[-1]["heatSetpointValue"] == 27 and held[-1]["setpointMode"] == "PermanentOverride"
    cloud.refuse = False
    await tick(hass, freezer, 6)
    assert len(kitchen()) == 1
    assert status(hass) == "Sending"


async def test_upload_that_did_not_arrive(hass, cloud, kitchen, freezer):  # noqa: F811
    cloud.forget = True
    await select(hass, "house_season", "Summer")
    await tick(hass, freezer, 3)
    assert status(hass) == "Problem"
    cloud.forget = False
    await tick(hass, freezer, 6)
    await tick(hass, freezer, 3)
    assert status(hass) == "Sent"


async def test_too_many_changes(hass, kitchen, freezer):
    count = len(kitchen())
    tomorrow = dt_util.now().date() + timedelta(days=1)
    for hour in range(0, 8, 2):
        await add(hass, "winter_schedule", "23", f"{tomorrow} 0{hour}:20:00", f"{tomorrow} 0{hour + 1}:00:00")
    await tick(hass, freezer, 1)
    assert len(kitchen()) == count
    assert status(hass) == "Problem"


def test_a_different_temperature_for_each_period():
    """Four periods in a day reach Honeywell as four temperatures."""
    calendar = Calendar()
    periods = ((24, 0, 10), (18, 10, 12), (24, 12, 18), (16, 18, 24))
    for temperature, begin, end in periods:
        day = datetime(2026, 1, 12)
        EventStore(calendar).add(
            Event(
                summary=str(temperature),
                start=day + timedelta(hours=begin),
                end=day + timedelta(hours=end),
                rrule=Recur.from_rrule("FREQ=DAILY"),
            )
        )
    week = build_week(calendar, date(2026, 1, 12), 20, 17)
    assert week == [[["00:00", 24.0], ["10:00", 18.0], ["12:00", 24.0], ["18:00", 16.0]]] * 7
