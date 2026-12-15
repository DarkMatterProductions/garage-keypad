"""Websocket commands used by the dashboard card.

Websocket commands are used instead of actions so that codes never appear
on the event bus, and so the logged-in user is always known.
"""

from __future__ import annotations

from itertools import islice
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN, HISTORY_LIMIT, RULE_BOTH, RULE_EITHER
from .manager import CodeError, KeypadManager


@callback
def async_register(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_people)
    websocket_api.async_register_command(hass, ws_set_code)
    websocket_api.async_register_command(hass, ws_clear_code)
    websocket_api.async_register_command(hass, ws_set_rule)
    websocket_api.async_register_command(hass, ws_history)
    websocket_api.async_register_command(hass, ws_settings)
    websocket_api.async_register_command(hass, ws_set_phone_enabled)


def _manager(hass, connection, msg) -> KeypadManager | None:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
    connection.send_error(msg["id"], "not_loaded", "Garage Keypad is not set up.")
    return None


def _may_manage(manager: KeypadManager, connection, person_id: str) -> bool:
    """Admins manage everyone; others only the person linked to their login."""
    if connection.user.is_admin:
        return True
    person = manager.people().get(person_id)
    return person is not None and person.attributes.get("user_id") == connection.user.id


@websocket_api.websocket_command({vol.Required("type"): "garage_keypad/people"})
@callback
def ws_people(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    if (manager := _manager(hass, connection, msg)) is None:
        return
    connection.send_result(
        msg["id"],
        [
            {
                "person_id": person_id,
                "name": state.name,
                "has_code": manager.has_code(person_id),
                "has_login": bool(state.attributes.get("user_id")),
                "rule": manager.rule(person_id),
                "can_set_rule": connection.user.is_admin,
            }
            for person_id, state in manager.people().items()
            if _may_manage(manager, connection, person_id)
        ],
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "garage_keypad/set_code",
        vol.Required("person_id"): str,
        vol.Required("code"): str,
    }
)
@websocket_api.async_response
async def ws_set_code(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    if (manager := _manager(hass, connection, msg)) is None:
        return
    if not _may_manage(manager, connection, msg["person_id"]):
        connection.send_error(msg["id"], "unauthorized", "Not your code.")
        return
    try:
        await manager.async_set_code(
            msg["person_id"],
            msg["code"],
            connection.user.id,
            connection.user.is_admin,
        )
    except CodeError as err:
        connection.send_error(msg["id"], err.key, str(err))
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "garage_keypad/clear_code",
        vol.Required("person_id"): str,
    }
)
@websocket_api.async_response
async def ws_clear_code(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    if (manager := _manager(hass, connection, msg)) is None:
        return
    if not _may_manage(manager, connection, msg["person_id"]):
        connection.send_error(msg["id"], "unauthorized", "Not your code.")
        return
    await manager.async_clear_code(msg["person_id"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "garage_keypad/set_rule",
        vol.Required("person_id"): str,
        vol.Required("rule"): vol.In([RULE_EITHER, RULE_BOTH]),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_set_rule(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    if (manager := _manager(hass, connection, msg)) is None:
        return
    try:
        await manager.async_set_rule(msg["person_id"], msg["rule"])
    except CodeError as err:
        connection.send_error(msg["id"], err.key, str(err))
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "garage_keypad/history",
        vol.Optional("limit", default=100): vol.All(
            int, vol.Range(min=1, max=HISTORY_LIMIT)
        ),
    }
)
@callback
def ws_history(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Newest first. Admins see everything; others see only their own."""
    if (manager := _manager(hass, connection, msg)) is None:
        return
    entries = (
        item
        for item in reversed(manager.history)
        if connection.user.is_admin or item["user_id"] == connection.user.id
    )
    connection.send_result(msg["id"], list(islice(entries, msg["limit"])))


@websocket_api.websocket_command({vol.Required("type"): "garage_keypad/settings"})
@callback
def ws_settings(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    if (manager := _manager(hass, connection, msg)) is None:
        return
    connection.send_result(
        msg["id"],
        {
            "phone_enabled": manager.phone_enabled,
            "can_change": connection.user.is_admin,
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "garage_keypad/set_phone_enabled",
        vol.Required("enabled"): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_set_phone_enabled(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    if (manager := _manager(hass, connection, msg)) is None:
        return
    await manager.async_set_phone_enabled(msg["enabled"])
    connection.send_result(msg["id"])
