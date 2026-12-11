"""Garage Keypad: decides who may open the door from keypad codes and phone taps."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import Event, HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.loader import async_get_integration

from .const import CONF_DEVICE_ID, DOMAIN
from .manager import KeypadManager
from .versions import MISMATCH, OK, firmware_status

PLATFORMS = [Platform.SENSOR]

type GkKeypadConfigEntry = ConfigEntry[KeypadManager]


async def async_setup_entry(hass: HomeAssistant, entry: GkKeypadConfigEntry) -> bool:
    if dr.async_get(hass).async_get(entry.data[CONF_DEVICE_ID]) is None:
        raise ConfigEntryNotReady("The ESPHome keypad device was not found")
    manager = KeypadManager(hass, entry)
    await manager.async_start()
    entry.runtime_data = manager
    entry.async_on_unload(manager.async_stop)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # The firmware and this integration are released together. Warn when they differ,
    # and re-check whenever the device is updated (for example after an OTA flash).
    async def _recheck(event: Event | None = None) -> None:
        if event is None or event.data.get("device_id") == entry.data[CONF_DEVICE_ID]:
            await _async_check_firmware(hass, entry)

    entry.async_on_unload(hass.bus.async_listen(dr.EVENT_DEVICE_REGISTRY_UPDATED, _recheck))
    await _recheck()
    return True


async def _async_check_firmware(hass: HomeAssistant, entry: GkKeypadConfigEntry) -> None:
    device = dr.async_get(hass).async_get(entry.data[CONF_DEVICE_ID])
    if device is None:
        return
    integration = await async_get_integration(hass, DOMAIN)
    wanted = str(integration.version)
    status, firmware = firmware_status(device.manufacturer, device.sw_version, wanted)
    issue_id = f"firmware_{entry.entry_id}"
    if status == OK:
        ir.async_delete_issue(hass, DOMAIN, issue_id)
        return
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id,
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="firmware_mismatch" if status == MISMATCH else "firmware_unknown",
        translation_placeholders={
            "device": device.name_by_user or device.name or "keypad",
            "firmware": firmware or "unknown",
            "integration": wanted,
        },
    )


async def async_unload_entry(hass: HomeAssistant, entry: GkKeypadConfigEntry) -> bool:
    ir.async_delete_issue(hass, DOMAIN, f"firmware_{entry.entry_id}")
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: GkKeypadConfigEntry) -> None:
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_remove()
