"""Room temperatures."""

from __future__ import annotations

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberMode,
)
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RoomThermostatConfigEntry
from .const import DEFAULT_TEMPS, MAX_TEMP, MIN_TEMP
from .controller import Room
from .entity import RoomEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RoomThermostatConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up temperatures."""
    for key, room in entry.runtime_data.rooms.items():
        async_add_entities(
            [TemperatureNumber(room, temp) for temp in DEFAULT_TEMPS],
            config_subentry_id=key,
        )


class TemperatureNumber(RoomEntity, NumberEntity):
    """One target temperature."""

    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX
    _attr_native_max_value = MAX_TEMP
    _attr_native_min_value = MIN_TEMP
    _attr_native_step = 0.5
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_should_poll = False

    def __init__(self, room: Room, key: str) -> None:
        """Initialize."""
        super().__init__(room, key, key.replace("_", " ").capitalize())
        self._key = key

    @property
    def native_value(self) -> float:
        """Return the temperature."""
        return self.room.temps[self._key]

    async def async_set_native_value(self, value: float) -> None:
        """Change the temperature."""
        await self.room.async_set_temp(self._key, value)
