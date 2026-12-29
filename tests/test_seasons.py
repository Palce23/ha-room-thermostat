"""Tests for Honeywell TCC seasons, with simulated thermostats."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from homeassistant.config_entries import ConfigSubentryData
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

from custom_components.honeywell_tcc_seasons.const import DOMAIN
from custom_components.honeywell_tcc_seasons.controller import temperature_from_title

T = "climate.bed"
ROME = ZoneInfo("Europe/Rome")
WED = "2026-01-14"


class Rig:
    """A house with one room and a fake thermostat."""

    def __init__(self, hass, freezer):
        self.ignore = False
        self.hass, self.freezer, self.calls, self.fail = hass, freezer, [], False

    async def start(self, season="Winter", when=f"{WED} 10:00", platform="fake", state="heat", **attrs):
        await self.hass.config.async_set_time_zone("Europe/Rome")
        self.freezer.move_to(self._time(when))
        self.attrs = {"hvac_modes": ["off", "heat", "cool"], "min_temp": 5, "max_temp": 35, "temperature": 18} | attrs
        er.async_get(self.hass).async_get_or_create("climate", platform, "x", suggested_object_id="bed")
        assert await async_setup_component(self.hass, "homeassistant", {})
        self.hass.states.async_set(T, state, self.attrs)
        self.entry = MockConfigEntry(
            domain=DOMAIN,
            data={"season": season},
            subentries_data=[
                ConfigSubentryData(data={"thermostat": T}, subentry_type="room", title="Bedroom", unique_id=None)
            ],
        )
        self.entry.add_to_hass(self.hass)
        assert await async_setup_component(self.hass, "climate", {})
        for name in ("set_hvac_mode", "set_temperature", "set_preset_mode"):
            self.hass.services.async_register("climate", name, self._service)
        self.hass.services.async_register("evohome", "set_zone_override", self._service)
        assert await self.hass.config_entries.async_setup(self.entry.entry_id)
        await self.hass.async_block_till_done(wait_background_tasks=True)

    async def _service(self, call):
        if self.fail:
            raise HomeAssistantError("cloud down")
        self.calls.append((call.service, {k: v for k, v in call.data.items() if k != "entity_id"}))
        if "temperature" in call.data and not self.ignore:
            self.manual(call.data["temperature"])

    @staticmethod
    def _time(when):
        return datetime.fromisoformat(when).replace(tzinfo=ROME)

    def manual(self, temperature):
        self.attrs = self.attrs | {"temperature": temperature}
        self.hass.states.async_set(T, self.hass.states.get(T).state, self.attrs)

    async def at(self, when):
        now = self._time(when) + timedelta(seconds=1)
        self.freezer.move_to(now)
        async_fire_time_changed(self.hass, now)
        await self.hass.async_block_till_done(wait_background_tasks=True)

    async def call(self, domain, service, entity, **data):
        await self.hass.services.async_call(domain, service, {"entity_id": entity, **data}, blocking=True)
        await self.hass.async_block_till_done(wait_background_tasks=True)

    async def mode(self, option):
        await self.call("select", "select_option", "select.bedroom_mode", option=option)

    async def season(self, option):
        await self.call("select", "select_option", "select.house_season", option=option)

    async def event(self, calendar, summary, start, end):
        dated = len(start) == 10
        keys = ("start_date", "end_date") if dated else ("start_date_time", "end_date_time")
        await self.call("calendar", "create_event", f"calendar.bedroom_{calendar}", summary=summary, **dict(zip(keys, (start, end))))

    @property
    def last(self):
        temps = [d.get("temperature", d.get("setpoint")) for _, d in self.calls if d.keys() & {"temperature", "setpoint"}]
        return temps[-1] if temps else None


@pytest.fixture
def rig(hass, freezer):
    return Rig(hass, freezer)


@pytest.mark.parametrize("platform", ["fake", "evohome"])
async def test_same_in_both_seasons(rig, platform):
    """Only temperatures and calendars differ; the thermostat's mode never changes."""
    await rig.start(platform=platform)
    await rig.event("winter_schedule", "Comfort", f"{WED} 09:00:00", f"{WED} 12:00:00")
    await rig.event("summer_schedule", "Comfort", f"{WED} 10:00:00", f"{WED} 11:00:00")
    for season, off, holiday, comfort in (("Winter", 5, 12, 20), ("Summer", 35, 30, 24)):
        await rig.season(season)
        for mode, wanted in (("Off", off), ("Holiday", holiday), ("Schedule", comfort)):
            await rig.mode(mode)
            assert rig.last == wanted
    await rig.at(f"{WED} 11:00:00")
    assert rig.last == 27
    await rig.season("Winter")
    assert rig.last == 20
    kinds = {name for name, _ in rig.calls}
    assert kinds == ({"set_zone_override"} if platform == "evohome" else {"set_temperature"})


async def test_blocks_and_titles(rig):
    await rig.start()
    assert rig.last == 16
    await rig.event("winter_schedule", "Comfort", f"{WED} 17:00:00", f"{WED} 19:00:00")
    await rig.event("winter_schedule", "21.5", f"{WED} 19:00:00", f"{WED} 22:00:00")
    for time, wanted in (("16:59:00", 16), ("17:00:00", 20), ("19:00:00", 21.5), ("22:00:00", 16)):
        await rig.at(f"{WED} {time}")
        assert rig.last == wanted
        assert float(rig.hass.states.get("sensor.bedroom_planned_temperature").state) == wanted


async def test_weekly_repeat_follows_clock_change(rig):
    await rig.start()
    entity = rig.hass.data["calendar"].get_entity("calendar.bedroom_winter_schedule")
    await entity.async_create_event(
        summary="Comfort",
        dtstart=rig._time("2026-01-14 07:00"),
        dtend=rig._time("2026-01-14 09:00"),
        rrule="FREQ=WEEKLY;BYDAY=MO,WE",
    )
    for when, wanted in (("2026-01-19 07:00", 20), ("2026-01-20 07:00", 16), ("2026-04-01 06:59", 16), ("2026-04-01 07:00", 20), ("2026-04-01 09:00", 16)):
        await rig.at(when)
        assert rig.last == wanted, when


async def test_edit_and_delete_block(rig):
    await rig.start()
    await rig.event("winter_schedule", "Comfort", f"{WED} 09:00:00", f"{WED} 12:00:00")
    assert rig.last == 20
    entity = rig.hass.data["calendar"].get_entity("calendar.bedroom_winter_schedule")
    uid = entity.event.uid
    await entity.async_update_event(
        uid, {"summary": "22", "dtstart": rig._time(f"{WED} 09:00"), "dtend": rig._time(f"{WED} 12:00")}
    )
    assert rig.last == 22
    await entity.async_delete_event(entity.event.uid)
    assert rig.last == 16


async def test_holiday_calendar(rig):
    await rig.start()
    await rig.event("holidays", "Away", "2026-01-15", "2026-01-17")
    await rig.at("2026-01-14 23:59")
    assert rig.last == 16
    await rig.at("2026-01-15 00:00")
    assert rig.last == 12
    await rig.mode("Off")
    assert rig.last == 5
    await rig.mode("Schedule")
    assert rig.last == 12
    await rig.at("2026-01-17 00:00")
    assert rig.last == 16


async def test_manual_change(rig):
    await rig.start()
    rig.manual(23)
    await rig.at(f"{WED} 10:30")
    assert rig.attrs["temperature"] == 23
    await rig.call("switch", "turn_on", "switch.bedroom_undo_manual_changes")
    await rig.at(f"{WED} 11:00")
    assert rig.attrs["temperature"] == 16
    await rig.call("switch", "turn_off", "switch.bedroom_undo_manual_changes")
    await rig.mode("Off")
    rig.manual(23)
    await rig.at(f"{WED} 11:30")
    assert rig.attrs["temperature"] == 5


async def test_retry_after_failure(rig):
    await rig.start()
    rig.fail = True
    await rig.mode("Off")
    rig.fail = False
    await rig.at(f"{WED} 10:01")
    assert rig.last == 16
    await rig.at(f"{WED} 10:06")
    assert rig.last == 5


async def test_ignored_command_is_sent_again(rig):
    """Evohome only logs a refused command, so the result is checked."""
    await rig.start()
    rig.ignore = True
    await rig.mode("Off")
    sent = len(rig.calls)
    rig.ignore = False
    await rig.at(f"{WED} 10:05")
    assert len(rig.calls) == sent
    await rig.at(f"{WED} 10:11")
    assert len(rig.calls) == sent + 1
    assert rig.attrs["temperature"] == 5


@pytest.mark.parametrize("gone", ["unavailable", "unknown"])
async def test_thermostat_comes_back(rig, gone):
    await rig.start()
    rig.hass.states.async_set(T, gone)
    await rig.mode("Off")
    assert rig.last == 16
    rig.hass.states.async_set(T, "heat", rig.attrs)
    await rig.hass.async_block_till_done(wait_background_tasks=True)
    assert rig.last == 5


async def test_hold_limits_and_mode(rig):
    await rig.start(season="Summer", state="off", max_temp=32, preset_modes=["none", "hold"], preset_mode="none")
    await rig.mode("Off")
    assert rig.calls[:2] == [("set_hvac_mode", {"hvac_mode": "heat"}), ("set_preset_mode", {"preset_mode": "hold"})]
    assert rig.last == 32


async def test_settings_survive_restart(rig):
    await rig.start()
    await rig.season("Summer")
    await rig.call("number", "set_value", "number.bedroom_summer_off", value=33)
    await rig.event("holidays", "Away", "2026-01-15", "2026-01-17")
    await rig.mode("Off")
    assert await rig.hass.config_entries.async_reload(rig.entry.entry_id)
    await rig.hass.async_block_till_done(wait_background_tasks=True)
    assert rig.hass.states.get("select.house_season").state == "Summer"
    assert rig.hass.states.get("select.bedroom_mode").state == "Off"
    assert rig.hass.states.get("calendar.bedroom_holidays").attributes["message"] == "Away"
    assert rig.last == 33


async def test_setup_screens(rig, hass_client):
    """Go through the same web requests as the Home Assistant interface."""
    hass = rig.hass
    for component in ("config", "calendar", "climate"):
        assert await async_setup_component(hass, component, {})
    hass.states.async_set(T, "heat", {})
    client = await hass_client()
    url = "/api/config/config_entries/flow"
    form = await (await client.post(url, json={"handler": DOMAIN})).json()
    assert form["data_schema"][0]["name"] == "season"
    result = await (await client.post(f"{url}/{form['flow_id']}", json={"season": "Winter", "account": "existing"})).json()
    assert result["type"] == "create_entry"
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    url = "/api/config/config_entries/subentries/flow"
    for kind in ("create_entry", "form"):
        form = await (await client.post(url, json={"handler": [entry.entry_id, "room"]})).json()
        assert [f["name"] for f in form["data_schema"]] == ["name", "thermostat"]
        result = await (await client.post(f"{url}/{form['flow_id']}", json={"name": "Bedroom", "thermostat": T})).json()
        assert result["type"] == kind
    assert result["errors"] == {"thermostat": "already_used"}
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get("select.bedroom_mode").state == "Schedule"
    sub = next(iter(entry.subentries))
    form = await (await client.post(url, json={"handler": [entry.entry_id, "room"], "subentry_id": sub})).json()
    result = await (await client.post(f"{url}/{form['flow_id']}", json={"name": "Main bedroom", "thermostat": T})).json()
    assert result["reason"] == "reconfigure_successful"
    assert entry.subentries[sub].title == "Main bedroom"
    await hass.async_block_till_done(wait_background_tasks=True)


@pytest.mark.parametrize(("title", "wanted"), [("21", 21), ("21,5 °C", 21.5), ("7am wake up", None), ("50", None), (None, None)])
def test_temperature_from_title(title, wanted):
    assert temperature_from_title(title) == wanted


async def manual(rig, temperature, until):
    await rig.call("honeywell_tcc_seasons", "set_manual", "select.bedroom_mode", temperature=temperature, until=until)


async def test_manual_replaces_the_calendar_until_its_time(rig):
    await rig.start()
    await rig.event("winter_schedule", "22", f"{WED} 11:00:00", f"{WED} 13:00:00")
    await manual(rig, 18.5, "12:00")
    assert rig.last == 18.5
    assert rig.hass.states.get("select.bedroom_mode").state == "Manual"
    until = rig.hass.states.get("sensor.bedroom_planned_temperature").attributes["manual_until"]
    assert until.astimezone(ROME).strftime("%d %H:%M") == "14 12:00"
    await rig.at(f"{WED} 11:30")
    assert rig.last == 18.5
    await rig.at(f"{WED} 12:00")
    assert rig.last == 22
    assert rig.hass.states.get("select.bedroom_mode").state == "Schedule"


async def test_manual_goes_back_to_off_and_can_be_tomorrow(rig):
    await rig.start()
    await rig.mode("Off")
    await manual(rig, 21, "09:00")  # 09:00 has passed today
    await manual(rig, 20, "09:00")
    await rig.at(f"{WED} 23:00")
    assert rig.last == 20
    await rig.at("2026-01-15 09:00")
    assert rig.last == 5
    assert rig.hass.states.get("select.bedroom_mode").state == "Off"


async def test_manual_can_be_ended_early_and_wins_over_a_holiday(rig):
    await rig.start()
    await rig.event("holidays", "Away", WED, "2026-01-16")
    assert rig.last == 12
    await manual(rig, 21, "18:00")
    assert rig.last == 21
    await rig.mode("Schedule")
    assert rig.last == 12


async def test_manual_from_the_mode_list(rig):
    """Without details it keeps the present temperature for two hours."""
    await rig.start()
    await rig.mode("Manual")
    assert rig.last == 16
    await rig.at(f"{WED} 11:59")
    assert rig.hass.states.get("select.bedroom_mode").state == "Manual"
    await rig.at(f"{WED} 12:00")
    assert rig.hass.states.get("select.bedroom_mode").state == "Schedule"


async def test_manual_that_ended_while_home_assistant_was_off(rig):
    await rig.start()
    await manual(rig, 21, "11:00")
    assert await rig.hass.config_entries.async_unload(rig.entry.entry_id)
    rig.freezer.move_to(rig._time(f"{WED} 15:00"))
    assert await rig.hass.config_entries.async_setup(rig.entry.entry_id)
    await rig.hass.async_block_till_done(wait_background_tasks=True)
    assert rig.last == 16


async def test_manual_end_is_sent_to_honeywell(rig):
    await rig.start(platform="evohome")
    await manual(rig, 21, "11:30")
    service, data = rig.calls[-1]
    assert service == "set_zone_override" and data["setpoint"] == 21
    assert data["duration"] == {"seconds": 5400}
    await rig.mode("Off")
    assert "duration" not in rig.calls[-1][1]


async def test_manual_is_not_for_the_season(rig):
    await rig.start()
    with pytest.raises(HomeAssistantError):
        await rig.call("honeywell_tcc_seasons", "set_manual", "select.house_season", temperature=20, until="12:00")
