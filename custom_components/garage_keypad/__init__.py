"""Garage Keypad: authorize HA people by keypad code or phone tap."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.device_registry import DeviceEntry
from homeassistant.helpers.typing import ConfigType

from . import websocket
from .const import (
    CONF_KEYPAD_DEVICE,
    DOMAIN,
    ESPHOME_CLOSE_EVENT,
    ESPHOME_EVENT,
    ESPHOME_TAP_EVENT,
    TAG_SCANNED_EVENT,
    VERSION,
)
from .manager import KeypadManager

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.EVENT, Platform.SENSOR, Platform.SWITCH]
CARD_URL = f"/{DOMAIN}_files/card.js"

type KeypadConfigEntry = ConfigEntry[KeypadManager]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    websocket.async_register(hass)
    card = Path(__file__).parent / "www" / "card.js"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(card), False)]
    )
    add_extra_js_url(hass, f"{CARD_URL}?v={VERSION}")
    return True


async def async_setup_entry(hass: HomeAssistant, entry: KeypadConfigEntry) -> bool:
    manager = KeypadManager(hass)
    await manager.async_load()
    entry.runtime_data = manager
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    @callback
    def _from_keypad(data) -> bool:
        # Ignore the same event coming from any other ESPHome device
        return data.get("device_id") == entry.data[CONF_KEYPAD_DEVICE]

    async def _received(event: Event) -> None:
        await manager.async_handle_code(str(event.data.get("code", "")))

    async def _tapped(event: Event) -> None:
        await manager.async_handle_tap(str(event.data.get("tag_id", "")))

    @callback
    def _close(event: Event) -> None:
        manager.handle_close()

    async def _scanned(event: Event) -> None:
        # The mobile app webhook sets the signed-in user on the event context
        await manager.async_handle_scan(
            str(event.data.get("tag_id", "")),
            event.data.get("device_id"),
            event.context.user_id,
        )

    entry.async_on_unload(
        hass.bus.async_listen(ESPHOME_EVENT, _received, event_filter=_from_keypad)
    )
    entry.async_on_unload(
        hass.bus.async_listen(ESPHOME_TAP_EVENT, _tapped, event_filter=_from_keypad)
    )
    entry.async_on_unload(
        hass.bus.async_listen(ESPHOME_CLOSE_EVENT, _close, event_filter=_from_keypad)
    )
    entry.async_on_unload(hass.bus.async_listen(TAG_SCANNED_EVENT, _scanned))
    entry.async_on_unload(manager.async_track_removals())
    return True


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: KeypadConfigEntry, device_entry: DeviceEntry
) -> bool:
    """Let the user delete leftover devices, but never the live keypad device.

    Without this hook Home Assistant greys out Delete for every device that
    still belongs to the entry, so stale devices from earlier versions stick.
    """
    return (DOMAIN, entry.entry_id) not in device_entry.identifiers


async def async_unload_entry(hass: HomeAssistant, entry: KeypadConfigEntry) -> bool:
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_close()
    return unloaded
