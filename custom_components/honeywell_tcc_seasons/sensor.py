"""What the room is aiming for."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import SeasonsConfigEntry
from .const import DOMAIN
from .controller import Room
from .entity import RoomEntity
from .honeywell_week import PROBLEM, SENDING, SENT, UNSUPPORTED


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SeasonsConfigEntry,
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
        season = self.room.house.season
        key = season.lower()
        registry = er.async_get(self.hass)
        entry_id = self.room.house.entry.entry_id

        def own(domain: str, unique_id: str) -> str | None:
            return registry.async_get_entity_id(domain, DOMAIN, unique_id)

        return {
            "active_mode": self.room.effective_mode,
            "manual_until": self.room.manual_until,
            "season": season,
            "comfort": self.room.temps[f"{key}_comfort"],
            "economy": self.room.temps[f"{key}_economy"],
            # The dashboard card finds the room's other entities here.
            "thermostat": self.room.thermostat,
            "calendar": own("calendar", f"{self.room.id}_calendar_{key}"),
            "status_entity": own("sensor", f"{self.room.id}_honeywell_calendar"),
            "season_entity": own("select", f"{entry_id}_season"),
        }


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
