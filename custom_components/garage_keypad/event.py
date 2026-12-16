"""Event entity: one event per authorization attempt."""

from homeassistant.components.event import EventEntity
from homeassistant.core import callback

from .const import (
    RESULT_AWAITING,
    RESULT_CLOSE,
    RESULT_DENIED,
    RESULT_GRANTED,
    RESULT_LOCKED_OUT,
)
from .entity import KeypadEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([AccessEvent(entry, "access")])


class AccessEvent(KeypadEntity, EventEntity):
    _attr_event_types = [
        RESULT_GRANTED,
        RESULT_DENIED,
        RESULT_LOCKED_OUT,
        RESULT_AWAITING,
        RESULT_CLOSE,
    ]

    @callback
    def _handle_access(self, result: str, info: dict) -> None:
        self._trigger_event(result, info)
        self.async_write_ha_state()
