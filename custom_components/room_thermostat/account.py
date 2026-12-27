"""Signs in to Honeywell through Home Assistant's own Honeywell integrations."""

from __future__ import annotations

import asyncio

from homeassistant.components.climate import ClimateEntityFeature
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.requirements import async_get_integration_with_requirements
from homeassistant.setup import async_setup_component

EVOHOME = "evohome"
HONEYWELL_US = "honeywell"


class CannotConnect(HomeAssistantError):
    """Honeywell could not be reached, or refused for now."""


class InvalidAuth(HomeAssistantError):
    """The email or password is wrong."""


async def async_check_evohome(
    hass: HomeAssistant, username: str, password: str, *, use_saved_login: bool
) -> None:
    """Sign in to the European service.

    Home Assistant remembers a failed evohome start until it restarts, so the
    login is always checked before evohome is started.
    """
    try:
        integration = await async_get_integration_with_requirements(hass, EVOHOME)
        await integration.async_get_component()
        import evohomeasync2 as ec2  # noqa: PLC0415

        from homeassistant.components.evohome.storage import (  # noqa: PLC0415
            TokenManager,
        )
    except (ImportError, HomeAssistantError) as err:
        raise CannotConnect(f"evohome support could not be loaded: {err}") from err

    tokens = TokenManager(hass, username, password, async_get_clientsession(hass))
    if not use_saved_login:
        # Otherwise a login saved earlier would hide a wrong password.
        tokens._store_initialized = True  # noqa: SLF001
    try:
        await ec2.EvohomeClient(tokens).update(dont_update_status=True)
    except ec2.BadUserCredentialsError as err:
        raise InvalidAuth("Honeywell did not accept the email or password") from err
    except (ec2.EvohomeError, TimeoutError) as err:
        raise CannotConnect(f"Honeywell could not be reached: {err}") from err


async def async_start_evohome(
    hass: HomeAssistant, username: str, password: str, *, use_saved_login: bool = True
) -> None:
    """Start evohome with this login, unless it is already running."""
    if EVOHOME in hass.config.components:
        return
    await async_check_evohome(
        hass, username, password, use_saved_login=use_saved_login
    )
    config = {EVOHOME: {CONF_USERNAME: username, CONF_PASSWORD: password}}
    if not await async_setup_component(hass, EVOHOME, config):
        raise CannotConnect("evohome did not start; restart Home Assistant to retry")


async def async_add_honeywell_us(
    hass: HomeAssistant, username: str, password: str
) -> None:
    """Add the US integration, which then keeps the login itself."""
    result = await hass.config_entries.flow.async_init(
        HONEYWELL_US,
        context={"source": SOURCE_USER},
        data={CONF_USERNAME: username, CONF_PASSWORD: password},
    )
    if result["type"] is FlowResultType.CREATE_ENTRY:
        return
    if result["type"] is FlowResultType.FORM:
        hass.config_entries.flow.async_abort(result["flow_id"])
        if (result.get("errors") or {}).get("base") == "invalid_auth":
            raise InvalidAuth("Honeywell did not accept the email or password")
    raise CannotConnect("Honeywell could not be reached")


def thermostats(hass: HomeAssistant, platform: str | None = None) -> dict[str, str]:
    """Return thermostats with a target temperature, as entity id to name."""
    registry = er.async_get(hass)
    found = {}
    for state in hass.states.async_all("climate"):
        entity = registry.async_get(state.entity_id)
        if platform and (entity is None or entity.platform != platform):
            continue
        features = state.attributes.get("supported_features", 0)
        # Leaves out the evohome controller, which has no temperature of its own.
        if features & ClimateEntityFeature.TARGET_TEMPERATURE:
            found[state.entity_id] = state.name
    return found


async def async_wait_for_thermostats(hass: HomeAssistant, platform: str) -> None:
    """Give a newly started integration up to 20 seconds to add its thermostats."""
    for _ in range(40):
        if thermostats(hass, platform):
            return
        await asyncio.sleep(0.5)
