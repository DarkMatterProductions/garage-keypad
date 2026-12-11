"""Constants for the Garage Keypad integration."""

DOMAIN = "garage_keypad"

CONF_DEVICE_ID = "device_id"
CONF_TAG_ID = "tag_id"
CONF_SALT = "salt"

CONF_PEOPLE = "people"
CONF_PERSON = "person"
CONF_PIN = "pin"
CONF_PIN_HASH = "pin_hash"
CONF_TAP_ALLOWED = "tap_allowed"

# Events sent by the ESPHome keypad firmware
EVENT_KEYPAD_CODE = "esphome.keypad_code"
# Fired by the Home Assistant companion app when a phone reads an NFC tag
EVENT_TAG_SCANNED = "tag_scanned"
# Fired by this integration with every decision, for automations that open the door
EVENT_ACCESS = f"{DOMAIN}_access"

METHOD_KEYPAD = "keypad"
METHOD_TAP = "tap"
