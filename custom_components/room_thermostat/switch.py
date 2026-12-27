"""Undo manual changes."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RoomThermostatConfigEntry
from .controller import Room
from .entity import RoomEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RoomThermostatConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up switches."""
    for key, room in entry.runtime_data.rooms.items():
        async_add_entities([UndoManualSwitch(room)], config_subentry_id=key)


class UndoManualSwitch(RoomEntity, SwitchEntity):
    """Put the planned temperature back after a manual change."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:undo"
    _attr_should_poll = False

    def __init__(self, room: Room) -> None:
        """Initialize."""
        super().__init__(room, "undo_manual", "Undo manual changes")

    @property
    def is_on(self) -> bool:
        """Return whether it is on."""
        return self.room.undo_manual

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on."""
        await self.room.async_set("undo_manual", True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off."""
        await self.room.async_set("undo_manual", False)
