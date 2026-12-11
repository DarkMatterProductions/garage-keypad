"""Result, person and failure-count sensors, shown on the ESPHome keypad's device."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import StateType

from . import GkKeypadConfigEntry
from .access import ACCEPTED, ENTERED, REJECTED
from .const import CONF_DEVICE_ID
from .manager import KeypadManager


@dataclass(frozen=True, kw_only=True)
class GkSensorDescription(SensorEntityDescription):
    value_fn: Callable[[KeypadManager], StateType]


SENSORS: tuple[GkSensorDescription, ...] = (
    GkSensorDescription(
        key="last_keypad_result",
        name="Last Keypad Result",
        device_class=SensorDeviceClass.ENUM,
        options=[ENTERED, ACCEPTED, REJECTED],
        value_fn=lambda m: m.keypad.result,
    ),
    GkSensorDescription(
        key="last_tap_result",
        name="Last Tap Result",
        device_class=SensorDeviceClass.ENUM,
        options=[ACCEPTED, REJECTED],
        value_fn=lambda m: m.tap.result,
    ),
    GkSensorDescription(
        key="last_keypad_person",
        name="Last Keypad Attempt Person",
        value_fn=lambda m: m.keypad.person,
    ),
    GkSensorDescription(
        key="last_tap_person",
        name="Last Tap Attempt Person",
        value_fn=lambda m: m.tap.person,
    ),
    GkSensorDescription(
        key="failed_keypad_attempts",
        name="Failed Keypad Attempts Since Last Success",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda m: m.keypad.failures,
    ),
    GkSensorDescription(
        key="failed_tap_attempts",
        name="Failed Tap Attempts Since Last Success",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda m: m.tap.failures,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: GkKeypadConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    device = dr.async_get(hass).async_get(entry.data[CONF_DEVICE_ID])
    info = DeviceInfo(
        identifiers=set(device.identifiers) if device and device.identifiers else None,
        connections=set(device.connections) if device and device.connections else None,
    )
    async_add_entities(
        GkSensor(entry, description, info) for description in SENSORS
    )


class GkSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    entity_description: GkSensorDescription

    def __init__(
        self, entry: GkKeypadConfigEntry, description: GkSensorDescription, info: DeviceInfo
    ) -> None:
        self.entity_description = description
        self._manager = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = info

    @property
    def native_value(self) -> StateType:
        return self.entity_description.value_fn(self._manager)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, self._manager.signal, self.async_write_ha_state
            )
        )
