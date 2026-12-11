"""ESPHome component: ST25DV tag that reports when a phone is held to it."""

import re

from esphome import automation
import esphome.codegen as cg
from esphome.components import i2c
import esphome.config_validation as cv
from esphome.const import CONF_ID

DEPENDENCIES = ["i2c"]
CONF_TAG_ID = "tag_id"
CONF_ON_TAP = "on_tap"

ns = cg.esphome_ns.namespace("gk_nfc_tag")
GkNfcTag = ns.class_("GkNfcTag", cg.Component, i2c.I2CDevice)


def validate_tag_id(value):
    value = cv.string_strict(value)
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,40}", value):
        raise cv.Invalid("tag_id must be 8-40 letters, digits, '-' or '_'")
    return value


CONFIG_SCHEMA = (
    cv.Schema(
        {
            cv.GenerateID(): cv.declare_id(GkNfcTag),
            cv.Required(CONF_TAG_ID): validate_tag_id,
            cv.Optional(CONF_ON_TAP): automation.validate_automation({}),
        }
    )
    .extend(cv.COMPONENT_SCHEMA)
    .extend(i2c.i2c_device_schema(0x53))
)


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)
    await i2c.register_i2c_device(var, config)
    cg.add(var.set_tag_id(config[CONF_TAG_ID]))
    for conf in config.get(CONF_ON_TAP, []):
        await automation.build_automation(
            var.get_tap_trigger(), [(cg.std_string, "x")], conf
        )
