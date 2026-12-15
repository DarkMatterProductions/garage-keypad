"""Switch: allow or block phone taps for everyone."""

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import SIGNAL_SETTINGS
from .entity import KeypadEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([PhoneTapSwitch(entry, "phone_tap")])


class PhoneTapSwitch(KeypadEntity, SwitchEntity):
    """On: phones can authorize people. Off: phone scans are denied.

    Automations can use it freely. People who change it by hand, in the
    dashboard or through the API, must be administrators, because turning
    it off lets "phone and code" people in with a code alone.
    """

    def __init__(self, entry, key: str) -> None:
        super().__init__(entry, key)
        self._manager = entry.runtime_data

    @property
    def is_on(self) -> bool:
        return self._manager.phone_enabled

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_SETTINGS, self.async_write_ha_state
            )
        )

    @callback
    def _handle_access(self, result: str, info: dict) -> None:
        """History does not change this switch."""

    async def _async_require_admin(self) -> None:
        user_id = self._context.user_id if self._context else None
        if user_id is None:  # an automation or the system
            return
        user = await self.hass.auth.async_get_user(user_id)
        if user is None or not user.is_admin:
            raise HomeAssistantError("Only administrators can change phone tap.")

    async def async_turn_on(self, **kwargs) -> None:
        await self._async_require_admin()
        await self._manager.async_set_phone_enabled(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self._async_require_admin()
        await self._manager.async_set_phone_enabled(False)
