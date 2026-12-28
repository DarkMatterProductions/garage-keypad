"""Shared entity base."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device import async_device_info_to_link_from_device_id
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import CONF_KEYPAD_DEVICE, DOMAIN, SIGNAL_ACCESS


class KeypadEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: ConfigEntry, key: str) -> None:
        self._entry = entry
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"

    @property
    def device_info(self) -> DeviceInfo | None:
        """Put every entity on the ESPHome keypad device chosen in the setup.

        The ESPHome device already has the status and Wi-Fi signal entities, so
        this keeps all of the keypad's entities in one place, under the device
        name and area the user gave it. If that device is gone, fall back to a
        device of our own so the entities are still grouped.
        """
        info = async_device_info_to_link_from_device_id(
            self.hass, self._entry.data[CONF_KEYPAD_DEVICE]
        )
        if info is not None:
            return info
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry.entry_id)}, name="Garage Keypad"
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_ACCESS, self._handle_access)
        )

    def _handle_access(self, result: str, info: dict) -> None:
        raise NotImplementedError
