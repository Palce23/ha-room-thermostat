"""Season and room mode."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RoomThermostatConfigEntry
from .const import MODES, SEASONS, WINTER
from .controller import House, Room
from .entity import RoomEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RoomThermostatConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up selects."""
    house = entry.runtime_data
    async_add_entities([SeasonSelect(house)])
    for key, room in house.rooms.items():
        async_add_entities([ModeSelect(room)], config_subentry_id=key)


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
        return "mdi:snowflake" if self._house.season == WINTER else "mdi:white-balance-sunny"

    async def async_select_option(self, option: str) -> None:
        """Change the season."""
        await self._house.async_set_season(option)
        self.async_write_ha_state()


class ModeSelect(RoomEntity, SelectEntity):
    """Schedule, Holiday or Off."""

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
        await self.room.async_set("mode", option)
