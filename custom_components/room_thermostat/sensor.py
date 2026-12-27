"""What the room is aiming for."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RoomThermostatConfigEntry
from .controller import Room
from .entity import RoomEntity
from .honeywell_week import PROBLEM, SENDING, SENT, UNSUPPORTED


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RoomThermostatConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up sensors."""
    for key, room in entry.runtime_data.rooms.items():
        async_add_entities([PlannedTemperature(room), HoneywellCalendar(room)], config_subentry_id=key)


class PlannedTemperature(RoomEntity, SensorEntity):
    """The planned temperature now."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_should_poll = False

    def __init__(self, room: Room) -> None:
        """Initialize."""
        super().__init__(room, "planned", "Planned temperature")

    @property
    def native_value(self) -> float | None:
        """Return the temperature."""
        return self.room.wanted

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Show why."""
        return {"active_mode": self.room.effective_mode, "season": self.room.house.season}


class HoneywellCalendar(RoomEntity, SensorEntity):
    """Whether the season's calendar is stored in the Honeywell account."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_icon = "mdi:cloud-upload"
    _attr_options = [SENT, SENDING, PROBLEM, UNSUPPORTED]
    _attr_should_poll = False

    def __init__(self, room: Room) -> None:
        """Initialize."""
        super().__init__(room, "honeywell_calendar", "Honeywell calendar")

    @property
    def native_value(self) -> str:
        """Return the state."""
        return self.room.honeywell.status

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Show details."""
        return {
            "last_sent": self.room.honeywell.sent_at,
            "problem": self.room.honeywell.problem,
        }
