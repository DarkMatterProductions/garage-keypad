# Garage Keypad: current state

Last updated: 2026-12-27

## What it is

A Home Assistant custom integration (installed with HACS) plus ESPHome firmware for an ESP32 garage keypad. People get in with a code typed at the keypad or by tapping a phone on an optional NFC tag. The ESP32 only reports events; Home Assistant decides who is allowed, using Persons.

## Version

0.4.6. The manifest, `const.py` and the firmware's `firmware_version` must match. `scripts/check_versions.py` checks this and `scripts/bump_version.py` changes them together.

## Layout

- `custom_components/garage_keypad/`: the integration. `manager.py` holds the access logic. Platforms are event, sensor and switch. `websocket.py` serves the dashboard card in `www/card.js`. Bundled blueprints in `blueprints/` are copied into the Home Assistant config folder on startup.
- `esphome/`: `garage-keypad.yaml`, the `gk_nfc_tag` component and the `gk_sleep` component (deep sleep, key wake and wake-key recovery). `garage-keypad.history.yaml` is its change history.
- `tests/`: unit tests, run with `python -I tests/test_manager.py` and `python -I tests/test_blueprint_sync.py`.
- `docs/images/chamberlain-keypad/`: images for the README's Chamberlain conversion guide.
- `docs/registry/history-schema.yaml`: the keys allowed in history files.
- `README.history.yaml`: change history for `README.md`.
- `.context/PLANNING_LOOP.md`: the process every change follows.

## Hardware documented in the README

- **Keypad hardware** section with two parts: the DEVMO uredset-246 membrane keypad (the model the docs assume) and a guide for converting a Chamberlain/LiftMaster `014D0974C` board into a matrix keypad. Both use the same ESP32 pins; only the `keys` map differs for the conversion.
- **NFC tag (ST25DV)** is optional. Without it codes work and phone taps are unavailable; the firmware logs NFC warnings.

## Sleep and debug (0.4.0)

- The keypad deep-sleeps after `awake_time` (10 s) with no key press and no connection activity. A key press wakes it on the column pins. `gk_sleep` rescans the matrix early in the boot to recover the key that woke it and passes it to the key collectors. If the finger has lifted, the key is lost and the first digit is missing.
- Nothing wakes it over Wi-Fi. USB data cannot wake it, but opening the serial port usually resets the board; a start by power-on or reset stays awake for `service_time` (5 min, 0s = off), and another authenticated API client (log viewer, upload) that stays connected 3 s keeps it awake while connected (since 0.4.2; the 3 s filter is 0.4.3, so the dashboard's short status checks do not count). It does not sleep during OTA, an NFC tag write or a held key. A key held for a minute switches to a timer sleep.
- A phone tap needs a key press first (`*` or a digit, not `A`-`D`). The integration's `TAP_WAIT` is 8 s so a tap right after the wake key still finds the keypad's detection message.
- **Debug mode** is a switch owned by the integration (stored in its settings, admin only). The firmware reads it by calling the integration's `garage_keypad.get_settings` action each time Home Assistant syncs (since 0.4.6; before that it read the switch by entity ID, so renaming it needed a re-flash), caches it in flash, and when on logs each key press (digits as typed) and wake details to the ESPHome log. Since 0.4.1 the firmware always logs which debug setting it uses (saved, then from Home Assistant) and warns if Home Assistant has not connected 8 s after the first client, or is connected but sends no setting within 5 s (0.4.3). It uses the saved setting when the call fails.
- **Entities (0.4.6).** The integration's four entities (Access, Last authorized, Phone tap, Debug mode) are attached to the ESPHome keypad device chosen in the setup, not to a device of their own, so they take that device's name and area. Their entity IDs can be recreated freely. A device of our own is only a fallback when the chosen device is gone, and the old one is removed on load.
- Not verified on hardware yet: the wake key capture rate, the idle current, and the ESPHome pin-hold behaviour. The code compiles and its config validates, but only a bench test shows them.

## Keypad hardware notes

- **Chamberlain keypad pins (0.4.3).** Measured on the author's board: `TP8` reaches GPIO13 and `TP9` GPIO14, the other way round from the membrane keypad's shipped `col3_pin`/`col4_pin` (14/13). The Chamberlain guide in the README sets `col3_pin: "13"`, `col4_pin: "14"` and `keypad_keys: "1234567890*#ABCD"`. `S14` (top bar, `B`) has not been tested.

## Events

- From the keypad: `esphome.keypad_code`, `esphome.keypad_nfc_tap`, `esphome.keypad_close`.
- From the integration: `garage_keypad_attempt`, `garage_keypad_access_granted`, `garage_keypad_close`.
- Only completed codes and `A`-`D` close presses reach Home Assistant. Individual key presses are not sent as events; they are only logged on the device when Debug mode is on.

## Open work

- **Bench checkpoint for sleep.** Flash a build, then measure how often the wake key is captured (turn on Debug mode and read the log) and the idle current with a meter. If capture is poor, decide between accepting it and flagging unidentified wakes so they do not count towards the lockout. That second option weakens the lockout slightly.
- Not included: a battery-voltage sensor in Home Assistant.

## Process

Changes follow `.context/PLANNING_LOOP.md`. After an approved change, update this file where current state changed, and append an entry to the sibling history file of each prescriptive document or config file changed.
