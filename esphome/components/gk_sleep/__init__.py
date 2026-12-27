"""ESPHome component: deep sleep that a key press wakes, and that key still counts.

The keypad sleeps most of the time. A key press wakes it, and this component
reads the matrix at the start of the boot to find out which key it was, so the
key can be passed on as the first key of the code. It sleeps again once nothing
has happened for `awake_time`. A start by power-on or reset (what opening the USB
serial port does) stays awake for `service_time` so the keypad can be updated
or watched, and another API client (the ESPHome log or an upload) keeps it awake.
"""

from esphome import automation
import esphome.codegen as cg
from esphome.components import deep_sleep, esp32, ota
from esphome.components.esp32.const import VARIANT_ESP32
import esphome.config_validation as cv
from esphome.const import CONF_ID

DEPENDENCIES = ["deep_sleep", "api"]

CONF_ENABLED = "enabled"
CONF_KEYS = "keys"
CONF_ROWS = "rows"
CONF_COLUMNS = "columns"
CONF_AWAKE_TIME = "awake_time"
CONF_BUSY_WHILE = "busy_while"
CONF_ON_WAKE_KEY = "on_wake_key"
CONF_DEEP_SLEEP_ID = "deep_sleep_id"
CONF_DEBUG_ENTITY = "debug_entity"
CONF_SERVICE_TIME = "service_time"

# ESP32 pins that can be driven (rows) or pulled down (columns) while asleep
RTC_PINS = {0, 2, 4, 12, 13, 14, 15, 25, 26, 27, 32, 33}

ns = cg.esphome_ns.namespace("gk_sleep")
GkSleep = ns.class_("GkSleep", cg.Component)


def _pins(value):
    value = cv.ensure_list(cv.int_)(value)
    if len(value) != 4:
        raise cv.Invalid("Give the 4 GPIO numbers of the keypad lines")
    for pin in value:
        if pin not in RTC_PINS:
            raise cv.Invalid(
                f"GPIO{pin} cannot be held while asleep. Use one of: "
                + ", ".join(str(p) for p in sorted(RTC_PINS))
            )
    if len(set(value)) != 4:
        raise cv.Invalid("Each keypad line needs its own pin")
    return value


def _validate(config):
    if set(config[CONF_ROWS]) & set(config[CONF_COLUMNS]):
        raise cv.Invalid("A pin cannot be both a row and a column")
    if len(config[CONF_KEYS]) != 16:
        raise cv.Invalid("keys needs 16 characters: 4 rows of 4 keys")
    return config


CONFIG_SCHEMA = cv.All(
    cv.Schema(
        {
            cv.GenerateID(): cv.declare_id(GkSleep),
            cv.GenerateID(CONF_DEEP_SLEEP_ID): cv.use_id(deep_sleep.DeepSleepComponent),
            cv.Optional(CONF_ENABLED, default=True): cv.boolean,
            cv.Required(CONF_ROWS): _pins,
            cv.Required(CONF_COLUMNS): _pins,
            cv.Required(CONF_KEYS): cv.string_strict,
            cv.Optional(
                CONF_AWAKE_TIME, default="10s"
            ): cv.positive_time_period_milliseconds,
            cv.Optional(CONF_DEBUG_ENTITY, default=""): cv.string,
            # 0s turns the service session off
            cv.Optional(
                CONF_SERVICE_TIME, default="5min"
            ): cv.positive_time_period_milliseconds,
            cv.Optional(CONF_BUSY_WHILE): cv.returning_lambda,
            cv.Optional(CONF_ON_WAKE_KEY): automation.validate_automation({}),
        }
    ).extend(cv.COMPONENT_SCHEMA),
    esp32.only_on_variant(
        supported=[VARIANT_ESP32], msg_prefix="Waking from the keypad"
    ),
    _validate,
)


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)
    cg.add(var.set_enabled(config[CONF_ENABLED]))
    cg.add(var.set_rows(config[CONF_ROWS]))
    cg.add(var.set_columns(config[CONF_COLUMNS]))
    cg.add(var.set_keys(config[CONF_KEYS]))
    cg.add(var.set_awake_time(config[CONF_AWAKE_TIME]))
    cg.add(var.set_debug_entity(config[CONF_DEBUG_ENTITY]))
    cg.add(var.set_service_time(config[CONF_SERVICE_TIME]))
    sleeper = await cg.get_variable(config[CONF_DEEP_SLEEP_ID])
    cg.add(var.set_deep_sleep(sleeper))
    if CONF_BUSY_WHILE in config:
        busy = await cg.process_lambda(
            config[CONF_BUSY_WHILE], [], return_type=cg.bool_
        )
        cg.add(var.set_busy_check(busy))
    for conf in config.get(CONF_ON_WAKE_KEY, []):
        await automation.build_automation(
            var.get_wake_key_trigger(), [(cg.uint8, "x")], conf
        )
    # Never sleep in the middle of an update
    ota.request_ota_state_listeners()
