"""Garage Keypad: authorize HA people by keypad code or phone tap."""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import (
    Event,
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device import (
    async_remove_stale_devices_links_keep_current_device,
)
from homeassistant.helpers.device_registry import DeviceEntry
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType

from . import websocket
from .blueprint_sync import sync_blueprints
from .const import (
    CONF_KEYPAD_DEVICE,
    DOMAIN,
    ESPHOME_CLOSE_EVENT,
    ESPHOME_EVENT,
    ESPHOME_TAP_EVENT,
    SERVICE_GET_SETTINGS,
    TAG_SCANNED_EVENT,
    VERSION,
)
from .manager import KeypadManager

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.EVENT, Platform.SENSOR, Platform.SWITCH]
CARD_URL = f"/{DOMAIN}_files/card.js"
BLUEPRINTS_DIR = Path(__file__).parent / "blueprints"

_LOGGER = logging.getLogger(__name__)

type KeypadConfigEntry = ConfigEntry[KeypadManager]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    websocket.async_register(hass)
    card = Path(__file__).parent / "www" / "card.js"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(card), False)]
    )
    add_extra_js_url(hass, f"{CARD_URL}?v={VERSION}")
    await _async_install_blueprints(hass)
    _async_register_services(hass)
    return True


@callback
def _async_register_services(hass: HomeAssistant) -> None:
    """Register the action the keypad calls to read its settings.

    The keypad asks for its settings by this fixed action name, not by the
    entity ID of a switch. Entity IDs change when the user recreates them, and
    the keypad is asleep and cannot be told.
    """

    async def _get_settings(call: ServiceCall) -> ServiceResponse:
        for entry in hass.config_entries.async_entries(DOMAIN):
            if entry.state is ConfigEntryState.LOADED:
                return {"debug": entry.runtime_data.debug_enabled}
        raise ServiceValidationError("Garage Keypad is not set up")

    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_SETTINGS,
        _get_settings,
        supports_response=SupportsResponse.ONLY,
    )


async def _async_install_blueprints(hass: HomeAssistant) -> None:
    """Put the bundled blueprints where Home Assistant lists them."""
    store: Store[dict[str, str]] = Store(hass, 1, f"{DOMAIN}_blueprints")
    installed = await store.async_load() or {}
    try:
        updated = await hass.async_add_executor_job(
            sync_blueprints, BLUEPRINTS_DIR, Path(hass.config.path("blueprints")), installed
        )
    except OSError:
        _LOGGER.warning("Could not install the bundled blueprints", exc_info=True)
        return
    if updated == installed:
        return
    await store.async_save(updated)
    # Blueprints are cached after the first listing, so make it look again
    try:
        from homeassistant.components.automation.helpers import async_get_blueprints

        await async_get_blueprints(hass).async_reset_cache()
    except Exception:  # noqa: BLE001 - only a refresh; a restart shows them anyway
        _LOGGER.debug("Could not refresh the blueprint list", exc_info=True)


@callback
def _async_unlink_other_devices(hass: HomeAssistant, entry: KeypadConfigEntry) -> None:
    """Drop the old "Garage Keypad" device and any previously chosen keypad.

    Before 0.4.6 the entities lived on a device of their own. They now live on
    the ESPHome keypad device, so that old device is left empty. This removes
    our link from every device except the keypad, which also deletes a device
    that no other integration uses. It does nothing if the keypad device is
    missing, because the entities are then on the fallback device.
    """
    keypad_id = entry.data[CONF_KEYPAD_DEVICE]
    if dr.async_get(hass).async_get(keypad_id) is None:
        return
    async_remove_stale_devices_links_keep_current_device(hass, entry.entry_id, keypad_id)


async def async_setup_entry(hass: HomeAssistant, entry: KeypadConfigEntry) -> bool:
    manager = KeypadManager(hass)
    await manager.async_load()
    entry.runtime_data = manager
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _async_unlink_other_devices(hass, entry)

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
    The keypad device is the ESPHome device chosen in the setup. The fallback
    device of our own is kept only while it holds the entities.
    """
    if device_entry.id == entry.data[CONF_KEYPAD_DEVICE]:
        return False
    if (DOMAIN, entry.entry_id) in device_entry.identifiers:
        return not er.async_entries_for_device(
            er.async_get(hass), device_entry.id, include_disabled_entities=True
        )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: KeypadConfigEntry) -> bool:
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_close()
    return unloaded
