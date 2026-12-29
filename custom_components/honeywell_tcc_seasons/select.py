"""Season and room mode."""

from __future__ import annotations

from datetime import time, timedelta

import voluptuous as vol

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.entity_platform import (
    AddConfigEntryEntitiesCallback,
    async_get_current_platform,
)

from . import SeasonsConfigEntry
from .const import (
    MANUAL,
    MANUAL_DEFAULT_HOURS,
    MAX_TEMP,
    MIN_TEMP,
    MODES,
    SEASONS,
    SERVICE_SET_MANUAL,
    WINTER,
)
from .controller import House, Room
from .entity import RoomEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SeasonsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up selects."""
    house = entry.runtime_data
    async_add_entities([SeasonSelect(house)])
    for key, room in house.rooms.items():
        async_add_entities([ModeSelect(room)], config_subentry_id=key)
    async_get_current_platform().async_register_entity_service(
        SERVICE_SET_MANUAL,
        {
            vol.Required("temperature"): vol.All(
                vol.Coerce(float), vol.Range(min=MIN_TEMP, max=MAX_TEMP)
            ),
            vol.Required("until"): cv.time,
        },
        "async_set_manual",
    )


class SeasonSelect(SelectEntity):
    """The season, which must match the heating/cooling switch."""

    _attr_has_entity_name = True
    _attr_name = "Season"
    _attr_options = SEASONS
    _attr_should_poll = False

    def __init__(self, house: House) -> None:
        """Initialize."""
        self._house = house
        self._attr_unique_id = f"{house.entry.entry_id}_season"
        self._attr_device_info = house.device_info

    @property
    def current_option(self) -> str:
        """Return the season."""
        return self._house.season

    @property
    def icon(self) -> str:
        """Return an icon for the season."""
        return "mdi:fire" if self._house.season == WINTER else "mdi:snowflake"

    async def async_select_option(self, option: str) -> None:
        """Change the season."""
        await self._house.async_set_season(option)
        self.async_write_ha_state()

    async def async_set_manual(self, temperature: float, until: time) -> None:
        """Explain that this is not a room."""
        raise ServiceValidationError("Choose the Mode of a room, not the season")


class ModeSelect(RoomEntity, SelectEntity):
    """Schedule, Manual, Holiday or Off."""

    _attr_icon = "mdi:home-thermometer"
    _attr_options = MODES
    _attr_should_poll = False

    def __init__(self, room: Room) -> None:
        """Initialize."""
        super().__init__(room, "mode", "Mode")

    @property
    def current_option(self) -> str:
        """Return the mode."""
        return self.room.mode

    async def async_select_option(self, option: str) -> None:
        """Change the mode."""
        if option == MANUAL:
            # Chosen without details: keep the present temperature for a while.
            wanted = self.room.wanted
            if wanted is None:
                raise ServiceValidationError("The room is not ready yet")
            await self.room.async_set_manual(wanted, timedelta(hours=MANUAL_DEFAULT_HOURS))
            return
        await self.room.async_set("mode", option)

    async def async_set_manual(self, temperature: float, until: time) -> None:
        """Hold a temperature until a time of day."""
        await self.room.async_set_manual(temperature, until)
