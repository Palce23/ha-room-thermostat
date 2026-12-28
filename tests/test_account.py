"""Sign-in tests, using the real evohome integration with recorded responses."""

import json
from pathlib import Path
from unittest.mock import patch

import aiosomecomfort
import evohomeasync2 as ec2
import pytest

from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from custom_components.honeywell_tcc_seasons.const import DOMAIN

LOGIN = {"username": "someone@example.com", "password": "secret-pw"}


def load(name):
    return json.loads((Path(__file__).parent / "fixtures" / f"{name}.json").read_text())


@pytest.fixture
def cloud():
    """A pretend Honeywell cloud: set error to make sign-in fail."""

    class Cloud:
        error = None

    cloud = Cloud()
    cloud.puts = []
    cloud.schedules = {}
    cloud.refuse = False
    cloud.forget = False

    async def post(self, url, /, **kwargs):
        if cloud.error:
            raise cloud.error
        if "session" in url:
            return {"sessionId": "s"}
        return {"access_token": "a", "token_type": "bearer", "expires_in": 1800, "refresh_token": "r"}

    async def request(self, method, url, **kwargs):
        await self._headers()
        if method == "PUT":
            if "schedule" in url:
                if cloud.refuse:
                    raise ec2.ApiRequestFailedError("refused")
                if not cloud.forget:
                    cloud.schedules[url] = kwargs["json"]
            cloud.puts.append((url, kwargs["json"]))
            return {"id": "1"}
        if url == "userAccount":
            return load("user_account")
        if "installationInfo" in url:
            return load("user_locations")
        if url in cloud.schedules:
            return cloud.schedules[url]
        if "schedule" in url:
            return load("schedule_dhw" if "domesticHotWater" in url else "schedule_zone")
        if "status" in url:
            return load("status")
        return {} if url == "accountInfo" else []

    with (
        patch("evohomeasync2.auth.CredentialsManagerBase._post_request", post),
        patch("_evohome.auth.AbstractAuth._make_request", request),
    ):
        yield cloud


async def start(hass, account):
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    return await hass.config_entries.flow.async_configure(flow["flow_id"], {"season": "Winter", "account": account})


async def finish(hass, flow, **data):
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], data)
    await hass.async_block_till_done(wait_background_tasks=True)
    return result


async def reconfigure(hass, entry):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
    )


async def select(hass, entity, option):
    await hass.services.async_call("select", "select_option", {"entity_id": f"select.{entity}", "option": option}, blocking=True)
    await hass.async_block_till_done(wait_background_tasks=True)


async def europe(hass):
    flow = await finish(hass, await start(hass, "europe"), **LOGIN)
    assert flow["step_id"] == "rooms"
    return flow


async def test_europe(hass, cloud, caplog):
    flow = await start(hass, "europe")
    assert flow["step_id"] == "account"
    cloud.error = ec2.BadUserCredentialsError("no")
    flow = await finish(hass, flow, **LOGIN)
    assert flow["errors"] == {"base": "invalid_auth"}
    cloud.error = ec2.AuthenticationFailedError("busy")
    flow = await finish(hass, flow, **LOGIN)
    assert flow["errors"] == {"base": "cannot_connect"}
    cloud.error = None
    flow = await finish(hass, flow, **LOGIN)
    assert flow["step_id"] == "rooms"
    offered = flow["data_schema"]({}) and next(iter(flow["data_schema"].schema.values())).config["include_entities"]
    assert "climate.kitchen" in offered and "climate.my_home" not in offered
    result = await finish(hass, flow, thermostats=["climate.kitchen", "climate.main_bedroom"])
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.state is ConfigEntryState.LOADED
    assert {s.title for s in entry.subentries.values()} == {"Kitchen", "Main Bedroom"}
    kitchen = er.async_get(hass).async_get("climate.kitchen").unique_id
    for season, wanted in (("Winter", 5), ("Summer", 35)):
        await select(hass, "house_season", season)
        await select(hass, "kitchen_mode", "Off")
        sent = [body for url, body in cloud.puts if kitchen in url and "heatSetpoint" in url]
        assert sent[-1]["heatSetpointValue"] == wanted and sent[-1]["setpointMode"] == "PermanentOverride"
    assert LOGIN["password"] not in caplog.text


async def test_restart(hass, cloud):
    """After a restart, a cloud outage recovers and a refused login asks again."""
    entry = (await finish(hass, await europe(hass), thermostats=["climate.kitchen"]))["result"]
    await hass.config_entries.async_unload(entry.entry_id)
    hass.config.components.remove("evohome")
    path = "custom_components.honeywell_tcc_seasons.account.async_check_evohome"
    from custom_components.honeywell_tcc_seasons.account import CannotConnect, InvalidAuth

    with patch(path, side_effect=CannotConnect("down")):
        await hass.config_entries.async_setup(entry.entry_id)
        assert entry.state is ConfigEntryState.SETUP_RETRY
    await hass.config_entries.async_unload(entry.entry_id)
    with patch(path, side_effect=InvalidAuth("no")):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    (flow,) = hass.config_entries.flow.async_progress()
    assert flow["context"]["source"] == "reauth"
    hass.config.components.add("evohome")
    result = await finish(hass, flow, username=LOGIN["username"], password="new-pw")
    assert result["reason"] == "login_saved"
    assert entry.data["password"] == "new-pw" and entry.data["season"] == "Winter"
    assert entry.state is ConfigEntryState.LOADED


async def test_change_login(hass, cloud):
    entry = (await finish(hass, await europe(hass), thermostats=[]))["result"]
    flow = await reconfigure(hass, entry)
    cloud.error = ec2.BadUserCredentialsError("no")
    flow = await finish(hass, flow, username=LOGIN["username"], password="wrong")
    assert flow["errors"] == {"base": "invalid_auth"}
    assert entry.data["password"] == LOGIN["password"]


async def test_us(hass):
    flow = await start(hass, "us")
    check = "homeassistant.components.honeywell.config_flow.HoneywellConfigFlow.is_valid"
    with patch(check, side_effect=aiosomecomfort.AuthError):
        flow = await finish(hass, flow, **LOGIN)
    assert flow["errors"] == {"base": "invalid_auth"}
    with (
        patch(check, return_value=True),
        patch("homeassistant.components.honeywell.async_setup_entry", return_value=True),
        patch("custom_components.honeywell_tcc_seasons.config_flow.async_wait_for_thermostats"),
    ):
        result = await finish(hass, flow, **LOGIN)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert "password" not in result["data"]
    assert hass.config_entries.async_entries("honeywell")[0].data == LOGIN
    flow = await reconfigure(hass, result["result"])
    assert flow["reason"] == "login_elsewhere"
