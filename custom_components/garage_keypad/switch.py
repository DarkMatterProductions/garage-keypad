"""Switches: settings that apply to the whole keypad."""

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import EntityCategory

from .const import SIGNAL_SETTINGS
from .entity import KeypadEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities(
        [PhoneTapSwitch(entry, "phone_tap"), DebugModeSwitch(entry, "debug_mode")]
    )


class SettingSwitch(KeypadEntity, SwitchEntity):
    """A keypad-wide setting. Changing it by hand needs an administrator.

    Automations can use these freely. People who change them by hand, in the
    dashboard or through the API, must be administrators.
    """

    _denied_message = "Only administrators can change this setting."

    def __init__(self, entry, key: str) -> None:
        super().__init__(entry, key)
        self._manager = entry.runtime_data

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_SETTINGS, self.async_write_ha_state
            )
        )

    @callback
    def _handle_access(self, result: str, info: dict) -> None:
        """History does not change these switches."""

    async def _async_require_admin(self) -> None:
        user_id = self._context.user_id if self._context else None
        if user_id is None:  # an automation or the system
            return
        user = await self.hass.auth.async_get_user(user_id)
        if user is None or not user.is_admin:
            raise HomeAssistantError(self._denied_message)


class PhoneTapSwitch(SettingSwitch):
    """On: phones can authorize people. Off: phone scans are denied.

    It needs an administrator because turning it off lets "phone and code"
    people in with a code alone.
    """

    _denied_message = "Only administrators can change phone tap."

    @property
    def is_on(self) -> bool:
        return self._manager.phone_enabled

    async def async_turn_on(self, **kwargs) -> None:
        await self._async_require_admin()
        await self._manager.async_set_phone_enabled(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self._async_require_admin()
        await self._manager.async_set_phone_enabled(False)


class DebugModeSwitch(SettingSwitch):
    """On: the keypad logs each key press to the ESPHome console.

    The logged keys include the digits of any code typed, so it needs an
    administrator. The keypad reads the setting each time it wakes up, through the
    get_settings action, so it does not depend on this switch's entity ID.
    """

    _attr_entity_category = EntityCategory.CONFIG
    _denied_message = "Only administrators can change debug mode."

    @property
    def is_on(self) -> bool:
        return self._manager.debug_enabled

    async def async_turn_on(self, **kwargs) -> None:
        await self._async_require_admin()
        await self._manager.async_set_debug_enabled(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self._async_require_admin()
        await self._manager.async_set_debug_enabled(False)
