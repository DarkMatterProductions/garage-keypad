"""Listens for keypad codes and phone taps, decides, and keeps the results."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store

from .access import UNKNOWN, Channel, find_person_by_pin
from .const import (
    CONF_DEVICE_ID,
    CONF_PEOPLE,
    CONF_SALT,
    CONF_TAG_ID,
    DOMAIN,
    EVENT_ACCESS,
    EVENT_KEYPAD_CODE,
    EVENT_TAG_SCANNED,
    METHOD_KEYPAD,
    METHOD_TAP,
)


class KeypadManager:
    """One per configured keypad."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.device_id: str = entry.data[CONF_DEVICE_ID]
        self.tag_id: str = entry.data[CONF_TAG_ID]
        self.keypad = Channel()
        self.tap = Channel()
        self.signal = f"{DOMAIN}_update_{entry.entry_id}"
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self._unsubs: list[Callable[[], None]] = []

    async def async_start(self) -> None:
        data = await self._store.async_load() or {}
        self.keypad = Channel.from_dict(data.get(METHOD_KEYPAD))
        self.tap = Channel.from_dict(data.get(METHOD_TAP))
        self._unsubs = [
            self.hass.bus.async_listen(EVENT_KEYPAD_CODE, self._on_code),
            self.hass.bus.async_listen(EVENT_TAG_SCANNED, self._on_tag),
        ]

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs = []
        await self._store.async_save(self._snapshot())

    def _snapshot(self) -> dict[str, Any]:
        return {METHOD_KEYPAD: self.keypad.as_dict(), METHOD_TAP: self.tap.as_dict()}

    @property
    def _people(self) -> list[dict[str, Any]]:
        return self.entry.options.get(CONF_PEOPLE, [])

    def _name(self, person_id: str | None) -> str:
        if not person_id:
            return UNKNOWN
        state = self.hass.states.get(person_id)
        return state.attributes.get("friendly_name", person_id) if state else person_id

    def _person_for_user(self, user_id: str | None) -> str | None:
        """The Person entity that belongs to a Home Assistant user."""
        if not user_id:
            return None
        for state in self.hass.states.async_all("person"):
            if state.attributes.get("user_id") == user_id:
                return state.entity_id
        return None

    async def _on_code(self, event: Event) -> None:
        # ESPHome adds the sending device's id to every event it fires
        if event.data.get("device_id") not in (None, self.device_id):
            return
        code = str(event.data.get("code", ""))

        self.keypad.begin()
        async_dispatcher_send(self.hass, self.signal)

        person_id = await self.hass.async_add_executor_job(
            find_person_by_pin, self.entry.data[CONF_SALT], self._people, code
        )
        self._finish(METHOD_KEYPAD, self.keypad, person_id is not None, person_id)

    async def _on_tag(self, event: Event) -> None:
        if event.data.get("tag_id") != self.tag_id:
            return
        person_id = self._person_for_user(event.context.user_id)
        config = next((p for p in self._people if p["person"] == person_id), None)
        allowed = bool(config and config.get("tap_allowed"))
        self._finish(METHOD_TAP, self.tap, allowed, person_id)

    def _finish(
        self, method: str, channel: Channel, accepted: bool, person_id: str | None
    ) -> None:
        name = self._name(person_id)
        channel.finish(accepted, name)
        self._store.async_delay_save(self._snapshot, 1)
        async_dispatcher_send(self.hass, self.signal)
        self.hass.bus.async_fire(
            EVENT_ACCESS,
            {
                "device_id": self.device_id,
                "method": method,
                "accepted": accepted,
                "person": name,
                "person_entity_id": person_id,
            },
        )
