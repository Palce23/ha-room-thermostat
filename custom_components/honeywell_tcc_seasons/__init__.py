"""Honeywell TCC seasons: per-room schedule, holiday and off for existing thermostats."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady

from .account import CannotConnect, InvalidAuth, async_start_evohome
from .card import async_register_card
from .const import PLATFORMS
from .controller import House

type SeasonsConfigEntry = ConfigEntry[House]


async def async_setup_entry(
    hass: HomeAssistant, entry: SeasonsConfigEntry
) -> bool:
    """Set up the house and its rooms."""
    if username := entry.data.get(CONF_USERNAME):
        try:
            await async_start_evohome(hass, username, entry.data[CONF_PASSWORD])
        except InvalidAuth as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except CannotConnect as err:
            raise ConfigEntryNotReady(str(err)) from err

    await async_register_card(hass)
    house = House(hass, entry)
    await house.async_load()
    entry.runtime_data = house
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    house.async_start()
    # Adding, changing or removing a room reloads the entry.
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: SeasonsConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(
    hass: HomeAssistant, entry: SeasonsConfigEntry
) -> bool:
    """Unload the house."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(
    hass: HomeAssistant, entry: SeasonsConfigEntry
) -> None:
    """Delete saved settings when the integration is removed."""
    await House(hass, entry).async_remove()
