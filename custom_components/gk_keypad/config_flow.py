"""UI setup: pick the keypad, then manage people from the integration's Configure button."""

from __future__ import annotations

import re
import secrets
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.selector import (
    BooleanSelector,
    DeviceSelector,
    DeviceSelectorConfig,
    EntitySelector,
    EntitySelectorConfig,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .access import hash_pin, valid_pin
from .const import (
    CONF_DEVICE_ID,
    CONF_PEOPLE,
    CONF_PERSON,
    CONF_PIN,
    CONF_PIN_HASH,
    CONF_SALT,
    CONF_TAG_ID,
    CONF_TAP_ALLOWED,
    DOMAIN,
)

_TAG_RE = re.compile(r"[A-Za-z0-9_-]{8,40}")


class GkKeypadConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            tag_id = user_input[CONF_TAG_ID].strip()
            if not _TAG_RE.fullmatch(tag_id):
                errors[CONF_TAG_ID] = "invalid_tag_id"
            else:
                await self.async_set_unique_id(user_input[CONF_DEVICE_ID])
                self._abort_if_unique_id_configured()
                device = dr.async_get(self.hass).async_get(user_input[CONF_DEVICE_ID])
                title = (device.name_by_user or device.name) if device else "Garage Keypad"
                return self.async_create_entry(
                    title=title,
                    data={
                        CONF_DEVICE_ID: user_input[CONF_DEVICE_ID],
                        CONF_TAG_ID: tag_id,
                        CONF_SALT: secrets.token_hex(16),
                    },
                    options={CONF_PEOPLE: []},
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_DEVICE_ID): DeviceSelector(
                    DeviceSelectorConfig(integration="esphome")
                ),
                vol.Required(CONF_TAG_ID): TextSelector(),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return GkKeypadOptionsFlow()


class GkKeypadOptionsFlow(OptionsFlow):
    """Add, edit and remove the people who may use the keypad."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        menu = ["add_person"]
        if self.config_entry.options.get(CONF_PEOPLE):
            menu.append("remove_person")
        return self.async_show_menu(step_id="init", menu_options=menu)

    async def async_step_add_person(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            people = list(self.config_entry.options.get(CONF_PEOPLE, []))
            person = user_input[CONF_PERSON]
            existing = next((p for p in people if p[CONF_PERSON] == person), None)
            record = {
                CONF_PERSON: person,
                CONF_TAP_ALLOWED: user_input[CONF_TAP_ALLOWED],
                # Editing someone without typing a PIN keeps their current one
                CONF_PIN_HASH: existing.get(CONF_PIN_HASH) if existing else None,
            }
            pin = (user_input.get(CONF_PIN) or "").strip()
            if pin:
                new_hash = hash_pin(self.config_entry.data[CONF_SALT], pin)
                if not valid_pin(pin):
                    errors[CONF_PIN] = "invalid_pin"
                elif any(
                    p[CONF_PERSON] != person and p.get(CONF_PIN_HASH) == new_hash for p in people
                ):
                    errors[CONF_PIN] = "pin_in_use"
                else:
                    record[CONF_PIN_HASH] = new_hash
            if not errors:
                people = [p for p in people if p[CONF_PERSON] != person] + [record]
                return self.async_create_entry(
                    title="", data={**self.config_entry.options, CONF_PEOPLE: people}
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_PERSON): EntitySelector(EntitySelectorConfig(domain="person")),
                vol.Optional(CONF_PIN): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
                vol.Required(CONF_TAP_ALLOWED, default=True): BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="add_person", data_schema=schema, errors=errors)

    async def async_step_remove_person(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        people = self.config_entry.options.get(CONF_PEOPLE, [])
        if user_input is not None:
            gone = set(user_input[CONF_PERSON])
            kept = [p for p in people if p[CONF_PERSON] not in gone]
            return self.async_create_entry(
                title="", data={**self.config_entry.options, CONF_PEOPLE: kept}
            )
        options = []
        for p in people:
            state = self.hass.states.get(p[CONF_PERSON])
            label = state.attributes.get("friendly_name", p[CONF_PERSON]) if state else p[CONF_PERSON]
            options.append(SelectOptionDict(value=p[CONF_PERSON], label=label))
        schema = vol.Schema(
            {vol.Required(CONF_PERSON): SelectSelector(SelectSelectorConfig(options=options, multiple=True))}
        )
        return self.async_show_form(step_id="remove_person", data_schema=schema)
