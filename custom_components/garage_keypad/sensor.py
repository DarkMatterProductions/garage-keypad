"""Sensor: who was last authorized."""

from homeassistant.components.sensor import RestoreSensor
from homeassistant.core import callback
from homeassistant.util import dt as dt_util

from .const import RESULT_GRANTED
from .entity import KeypadEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([LastUserSensor(entry, "last_user")])


class LastUserSensor(KeypadEntity, RestoreSensor):
    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (data := await self.async_get_last_sensor_data()) is not None:
            self._attr_native_value = data.native_value
        if (state := await self.async_get_last_state()) is not None:
            self._attr_extra_state_attributes = {
                key: state.attributes[key]
                for key in ("person_entity_id", "methods", "used_at")
                if key in state.attributes
            }

    @callback
    def _handle_access(self, result: str, info: dict) -> None:
        if result != RESULT_GRANTED:
            return
        self._attr_native_value = info["name"]
        self._attr_extra_state_attributes = {
            "person_entity_id": info["person_entity_id"],
            "methods": info["methods"],
            "used_at": dt_util.now().isoformat(),
        }
        self.async_write_ha_state()
