"""Shared base for room entities."""

from __future__ import annotations

from homeassistant.helpers.entity import Entity

from .controller import Room


class RoomEntity(Entity):
    """An entity that belongs to a room."""

    _attr_has_entity_name = True

    def __init__(self, room: Room, key: str, name: str) -> None:
        """Initialize."""
        self.room = room
        self._attr_name = name
        self._attr_unique_id = f"{room.id}_{key}"
        self._attr_device_info = room.device_info

    async def async_added_to_hass(self) -> None:
        """Refresh when the plan changes."""
        await super().async_added_to_hass()
        self.async_on_remove(self.room.async_add_listener(self._async_plan_changed))

    def _async_plan_changed(self) -> None:
        self.async_write_ha_state()
