"""Constants for the Garage Keypad integration."""

DOMAIN = "garage_keypad"
VERSION = "0.4.6"

CONF_KEYPAD_DEVICE = "keypad_device_id"

ESPHOME_EVENT = "esphome.keypad_code"
ESPHOME_TAP_EVENT = "esphome.keypad_nfc_tap"
ESPHOME_CLOSE_EVENT = "esphome.keypad_close"
TAG_SCANNED_EVENT = "tag_scanned"

# The action the keypad firmware calls to read its settings (see __init__.py)
SERVICE_GET_SETTINGS = "get_settings"

EVENT_ATTEMPT = "garage_keypad_attempt"
EVENT_ACCESS_GRANTED = "garage_keypad_access_granted"
EVENT_CLOSE = "garage_keypad_close"
SIGNAL_ACCESS = "garage_keypad_access"
SIGNAL_SETTINGS = "garage_keypad_settings"

RESULT_GRANTED = "granted"
RESULT_DENIED = "denied"
RESULT_LOCKED_OUT = "locked_out"
RESULT_AWAITING = "awaiting_second"
RESULT_CLOSE = "close"

METHOD_CODE = "code"
METHOD_PHONE = "phone"
METHOD_KEYPAD = "keypad"  # a close key, which needs no code or phone

RULE_EITHER = "either"
RULE_BOTH = "both"

MIN_CODE_LENGTH = 6
MAX_CODE_LENGTH = 8

# Phone taps
TAP_WINDOW = 30  # a scan must arrive this soon after the keypad detects a phone
# How long a scan waits for a late detection message. A keypad woken by a key
# press may still be reconnecting to Wi-Fi when the phone's scan arrives.
TAP_WAIT = 8
REPEAT_COOLDOWN = 5  # ignore the same person's phone repeating this quickly

# "Both" rule: time allowed between the two steps
SECOND_STEP_WINDOW = 60

# Wrong codes at the keypad
MAX_FAILURES = 5
FAILURE_WINDOW = 300  # seconds
LOCKOUT_TIME = 30  # seconds

# Code changes by non-admins (stops guessing others' codes via "already used")
MAX_CHANGES = 5
CHANGE_WINDOW = 3600  # seconds

HISTORY_LIMIT = 2000  # newest entries kept
