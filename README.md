# Garage Keypad for Home Assistant

A keypad-and-phone-tap entry system for a garage door, built from an ESP32, a numeric keypad and an NFC tag. People get in with a **PIN** or by **holding their phone to the keypad**. Home Assistant decides who is allowed, using your **Persons**, and reports every attempt as sensors.

> **Status: early release (0.1.0).** The decision logic is unit tested, and the ESPHome configuration validates. The integration has **not yet been run on a live Home Assistant instance**, and the firmware has **not yet been run on real hardware**. Expect to fix small things on first use, and please report them.

## Contents

- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Parts list](#parts-list)
- [Wiring](#wiring)
- [Installation](#installation)
- [Versioning: firmware and integration stay in step](#versioning-firmware-and-integration-stay-in-step)
- [Adding people](#adding-people)
- [Opening the door](#opening-the-door)
- [Entities and events](#entities-and-events)
- [ESPHome source code](#esphome-source-code)
- [Security notes](#security-notes)
- [Troubleshooting](#troubleshooting)
- [Limitations](#limitations)
- [Development](#development)

## What it does

Two ways in, one set of rules:

| Way in | What the person does | Who Home Assistant says they are |
|---|---|---|
| **Keypad** | Types their 4-8 digit PIN, then `#` | The Person that PIN belongs to |
| **Phone tap** | Holds a phone with the Home Assistant app to the keypad's NFC tag | The Person linked to the Home Assistant user logged in on that phone |

For each way in, the integration keeps the **last result**, **who it was**, and **how many failures since the last success**. It also fires a `garage_keypad_access` event for every decision, so an automation can open the door.

Everything is configured in the Home Assistant UI. There are no triggers, templates or automations to write just to get the sensors working.

People who have no Home Assistant account can still use the keypad: a Person with a PIN is enough.

## How it works

```
 Phone tap                                   Keypad
 ---------                                   ------
 Phone touches NFC tag                       Person types 1234#
        |                                           |
        v                                           v
 HA app opens the tag URL                    ESP32 sends event
 and fires "tag_scanned"                     "esphome.keypad_code"
 (carries the HA user)                       (carries the code)
        |                                           |
        +---------------------+---------------------+
                              v
                  Garage Keypad integration
              matches PIN / user to a Person
                              |
        +---------------------+----------------------+
        v                     v                      v
  sensors update      "garage_keypad_access"       counters reset on
  (result, person,    event fires, for your    success, +1 on a
   failures)          door automation          failure
```

**The ESP32 never decides anything.** It reports what happened (a code was typed, a phone is near), and Home Assistant decides. No PINs are stored on the device.

### Phone taps

1. On boot, the `gk_nfc_tag` ESPHome component writes a small NFC message into the ST25DV chip: the URL `https://www.home-assistant.io/tag/<your tag id>` plus Android app records that point at the Home Assistant app. It only rewrites the chip if the content differs, to spare its memory, and checks it again after each phone leaves.
2. A phone held to the tag reads that URL. The Home Assistant companion app handles it and tells Home Assistant the tag was scanned. Home Assistant records **which user** did it.
3. The ESP32 separately notices the phone's radio field and pulses the **Tap** sensor (Detected, then Clear after about 3 seconds).
4. The integration looks up which Person that user belongs to (the Person's linked user) and checks that Person's **Allow phone tap** setting.

### Keypad

1. The keypad collects up to 8 digits, ended with `#`. `*` clears what was typed. It gives up after 10 seconds.
2. The ESP32 sends the code to Home Assistant as an event.
3. The integration hashes the code and compares it with each Person's stored PIN hash.

### Decision rules

| Situation | Result | Person shown |
|---|---|---|
| PIN matches a Person | `accepted` | That Person |
| PIN matches nobody | `rejected` | `Unknown` |
| Tap by a user whose Person has **Allow phone tap** on | `accepted` | That Person |
| Tap by a user whose Person has it off | `rejected` | That Person |
| Tap by a user with no Person in this list | `rejected` | `Unknown` |

An accepted attempt resets that input's failure counter to 0. A rejected one adds 1. The keypad and phone counters are separate.

## Requirements

**Home Assistant**
- Home Assistant 2025.1 or newer
- [HACS](https://hacs.xyz/) installed
- The **ESPHome** integration set up, with your keypad adopted (see [Installation](#installation))
- One **Person** per allowed user. For phone taps, the Person must be linked to a Home Assistant user.

**Phones (for phone taps)**
- The Home Assistant companion app, signed in as that user, with NFC available
- A way for the phone to reach Home Assistant from the driveway (Home Assistant Cloud, a VPN, or a reverse proxy), because the tap is reported through the app

**ESPHome**
- ESPHome 2025.x or newer (written and validated against 2026.11)

## Parts list

| Part | Notes |
|---|---|
| ESP32 development board | Developed on a Denky32 (ESP32-WROOM-32). Any ESP32 board with the pins below free works. |
| 12-key (3x4) matrix keypad | 7 pins. Choose a weatherproof one for outdoor use. |
| ST25DV NFC tag board | I2C dynamic NFC tag with antenna. The firmware is written for the 4 Kbit (512-byte) part, the ST25DV04K. Larger parts (16K/64K) need a different capability-container header, which is **not yet supported** or tested. |
| Power supply | 5 V USB or a regulated supply for the ESP32 board. |
| Enclosure and wire | Keep the NFC antenna on the outer face and away from metal, which weakens the field. |
| Pull-up resistors (maybe) | 4.7 kΩ on SDA and SCL, only if your NFC board doesn't already have them. |

Not included: whatever actually opens your door (a relay, a smart opener, a cover entity). This project tells Home Assistant **who** is at the keypad. See [Opening the door](#opening-the-door).

## Wiring

All logic is 3.3 V.

**ST25DV NFC board**

| Board pin | ESP32 pin |
|---|---|
| VCC | 3V3 |
| GND | GND |
| SDA | GPIO21 |
| SCL | GPIO22 |

**Keypad.** Keypad makers order the 7 pins differently, so find the rows and columns with a multimeter's continuity test: press a key and see which two pins connect.

| Keypad line | ESP32 pin |
|---|---|
| Row 1 (keys 1 2 3) | GPIO13 |
| Row 2 (keys 4 5 6) | GPIO14 |
| Row 3 (keys 7 8 9) | GPIO27 |
| Row 4 (keys * 0 #) | GPIO26 |
| Column 1 (keys 1 4 7 *) | GPIO25 |
| Column 2 (keys 2 5 8 0) | GPIO33 |
| Column 3 (keys 3 6 9 #) | GPIO32 |

If you use different pins, change them in the ESPHome file.

## Installation

Do these in order.

### 1. Build and flash the keypad

The firmware lives in this repository, at the same version as the integration. Your ESPHome project only needs a short file that pulls it in at a **pinned version**:

```yaml
substitutions:
  name: garage-door-opener-key
  friendly_name: Garage Door Opener Keypad
  nfc_tag_id: "gk-front-garage-01"   # 8-40 letters, digits, - or _

packages:
  keypad: github://OWNER/ha-garage-keypad/esphome/garage-keypad.yaml@v0.1.0
```

1. In the ESPHome dashboard, create a new device and use the file above. Replace `OWNER` with the GitHub account that hosts this repository.
2. Use the **same version** after the `@` as the integration you install in step 3. Both must be `0.1.0`, or whatever release you chose. See [Versioning](#versioning-firmware-and-integration-stay-in-step).
3. Add the secrets from [`esphome/secrets.example.yaml`](esphome/secrets.example.yaml) to your ESPHome `secrets.yaml`, with your own values.
4. Pick your `nfc_tag_id` and note it. You'll enter it in Home Assistant.
5. Flash the ESP32. Watch the log: on first boot you should see `Writing tag content`, then `Tag content verified`.

Prefer to keep a full copy of the configuration in your own project? Copy [`esphome/garage-keypad.yaml`](esphome/garage-keypad.yaml) (shown in full [below](#esphome-source-code)) instead. It still fetches its component at the matching version, as long as you leave `firmware_version` alone.

### 2. Adopt the device in Home Assistant

1. Go to **Settings → Devices & services**. The keypad should appear under ESPHome. Add it with its encryption key.
2. Open the ESPHome entry, choose your device, press **Configure**, and turn on **Allow the device to perform Home Assistant actions**.

   Without this, the keypad's events never reach Home Assistant and nothing will happen when someone types a PIN.

### 3. Install this integration with HACS

1. In Home Assistant, open **HACS**.
2. Open the three-dot menu (top right) and choose **Custom repositories**.
3. Paste this repository's URL, set **Type** to **Integration**, and press **Add**.
4. Find **Garage Keypad** in HACS, press **Download**, then **restart Home Assistant**.

### 4. Add the integration

1. Go to **Settings → Devices & services → Add integration** and choose **Garage Keypad**.
2. Pick your keypad in **Keypad device**. The list shows only ESPHome devices.
3. Enter the same **NFC tag ID** you set as `nfc_tag_id`.

The six sensors appear on the keypad's own device page, next to Tap, Status and WiFi Signal.

## Versioning: firmware and integration stay in step

The firmware and the integration are one product with one version number. A change to what the keypad sends or what the integration expects ships as a new release of both, so the two parts you run should always match.

**How the match is kept:**

- **One version, three places.** `custom_components/garage_keypad/manifest.json` (the integration), `firmware_version` in `esphome/garage-keypad.yaml` (the firmware) and the release tag (`v0.1.0`) must be identical. `scripts/check_versions.py` fails the build if they differ, and the release workflow refuses to publish a tag that doesn't match.
- **The firmware pulls its own component at its own version.** The firmware file fetches `gk_nfc_tag` from this repository at `v${firmware_version}`, never from a moving branch. So pinning the firmware pins the component too.
- **The firmware reports its version.** It declares itself as the ESPHome project `garage_keypad.firmware`, so Home Assistant shows its version on the device page.
- **The integration checks it.** When it starts, and after every device update such as an over-the-air flash, it compares the firmware's version with its own. If they differ, or the device isn't running this firmware, Home Assistant shows a warning under **Settings → System → Repairs**. The warning clears by itself once they match.

**To release a new version** (maintainers):

```
python scripts/bump_version.py 0.2.0     # sets the integration and firmware together
git commit -am "Release 0.2.0" && git tag v0.2.0 && git push --tags
```

**To update your installation:**

1. In HACS, update **Garage Keypad** to the new release, then restart Home Assistant.
2. In your ESPHome stub, change the `@v...` after the package to the same version, then **Install** the device.

Until you flash the firmware, the Repairs warning tells you the two differ. The keypad keeps working in the meantime, but a release may have changed what it sends, so update both promptly.

## Adding people

1. On the Garage Keypad entry, press **Configure**.
2. Choose **Add or edit a person**.
3. Pick a **Person**.
4. Optionally set a **Keypad PIN** (4-8 digits). Each PIN must be different from everyone else's.
5. Switch **Allow phone tap** on or off.

To change someone, repeat the steps for the same Person. Leave the PIN empty to keep their current PIN. To remove people, choose **Remove people** in the same menu.

For a phone tap to work, the Person must be linked to a Home Assistant user (Settings → People → the Person → "Allow person to login"). A Person with no user can still use a PIN.

## Opening the door

The integration decides who is allowed. It does not open the door itself, because that depends on your opener. Each decision fires a `garage_keypad_access` event, so one automation does it:

```yaml
alias: Open the garage for the keypad
triggers:
  - trigger: event
    event_type: garage_keypad_access
    event_data:
      accepted: true
actions:
  - action: cover.open_cover      # or button.press, switch.turn_on, ...
    target:
      entity_id: cover.garage_door
```

To open it only for the keypad, or only for one person, add `method: keypad` or `person: Alice` under `event_data`.

## Entities and events

### Sensors (created by this integration)

| Entity | Values |
|---|---|
| Last Keypad Result | `entered`, `accepted`, `rejected` |
| Last Tap Result | `accepted`, `rejected` |
| Last Keypad Attempt Person | The Person's name, or `Unknown` |
| Last Tap Attempt Person | The Person's name, or `Unknown` |
| Failed Keypad Attempts Since Last Success | A whole number |
| Failed Tap Attempts Since Last Success | A whole number |

`entered` only lasts an instant, because Home Assistant decides straight away. Values are kept across restarts.

### Entities from the ESPHome device

| Entity | Values |
|---|---|
| Tap | `Detected` while a phone is held to the keypad, otherwise `Clear` |
| Status | The device's connection state |
| WiFi Signal | Signal strength |

### Events

| Event | Direction | Data |
|---|---|---|
| `esphome.keypad_code` | keypad → Home Assistant | `code`, `device_id` |
| `esphome.keypad_nfc_tap` | keypad → Home Assistant | `tag_id`, `device_id` (not used by the integration, available for your own automations) |
| `tag_scanned` | Home Assistant app → Home Assistant | `tag_id`, `device_id` of the phone, and the scanning user in the event context |
| `garage_keypad_access` | integration → your automations | `device_id`, `method` (`keypad` or `tap`), `accepted`, `person`, `person_entity_id` |

## ESPHome source code

The firmware has two parts: the device configuration, and a small custom component, `gk_nfc_tag`, that drives the ST25DV chip. The same files are in this repository under [`esphome/`](esphome/).

### Device configuration: `garage-keypad.yaml`

```yaml
# Garage door keypad: 12-key matrix keypad + ST25DV NFC tag on an ESP32.
# Board: Denky32 (ESP32-WROOM-32). Any ESP32 dev board with these pins free works.

substitutions:
  # Released together with the Home Assistant integration: this must equal the
  # version in custom_components/garage_keypad/manifest.json. Do not override it.
  firmware_version: "0.1.0"
  name: garage-door-opener-key
  friendly_name: Garage Door Opener Keypad
  # The ID written into the NFC tag. Enter the same value when adding the
  # "Garage Keypad" integration in Home Assistant. 8-40 letters, digits, - or _.
  nfc_tag_id: "gk-front-garage-01"

esphome:
  name: ${name}
  friendly_name: ${friendly_name}
  # Home Assistant reads this to check the firmware matches the integration.
  project:
    name: garage_keypad.firmware
    version: ${firmware_version}

esp32:
  variant: esp32

# Fetches the gk_nfc_tag component from this repository, at the SAME version as this
# file, so the firmware and its component can never drift apart.
# Replace OWNER with the GitHub account that hosts the repository.
external_components:
  - source:
      type: git
      url: https://github.com/OWNER/ha-garage-keypad
      ref: v${firmware_version}
      path: esphome/components
    components: [gk_nfc_tag]
  # Working from a local checkout instead? Use this and remove the block above:
  # - source:
  #     type: local
  #     path: components

logger:

api:
  encryption:
    key: !secret api_encryption_key

ota:
  - platform: esphome

wifi:
  ssid: !secret wifi_ssid
  password: !secret wifi_password
  ap:
    ssid: "Garage Keypad Fallback"
    password: !secret ap_password

captive_portal:

binary_sensor:
  - platform: status
    name: Status
  # True while a phone is held to the tag. Shows as Detected / Clear in Home Assistant.
  - platform: template
    id: tap
    name: Tap
    device_class: occupancy

sensor:
  - platform: wifi_signal
    name: WiFi Signal

script:
  # Holds "Tap" at Detected for a moment so Home Assistant sees the change.
  - id: tap_pulse
    mode: restart
    then:
      - binary_sensor.template.publish:
          id: tap
          state: ON
      - delay: 3s
      - binary_sensor.template.publish:
          id: tap
          state: OFF

i2c:
  sda: GPIO21
  scl: GPIO22

# ST25DV NFC tag: writes the tag URL, then reports phones held to it.
gk_nfc_tag:
  tag_id: ${nfc_tag_id}
  on_tap:
    - script.execute: tap_pulse
    - homeassistant.event:
        event: esphome.keypad_nfc_tap
        data:
          tag_id: !lambda 'return x;'

# Check your keypad's pinout: manufacturers order these 7 pins differently.
matrix_keypad:
  id: keypad
  rows:
    - pin: GPIO13
    - pin: GPIO14
    - pin: GPIO27
    - pin: GPIO26
  columns:
    - pin: GPIO25
    - pin: GPIO33
    - pin: GPIO32
  keys: "123456789*0#"
  debounce_time: 20

# Collects a PIN: 4-8 digits then "#". "*" clears. Sent to Home Assistant, which
# decides whether it is valid. The keypad itself never knows any PINs.
key_collector:
  - id: pin_entry
    source_id: keypad
    max_length: 8
    end_keys: "#"
    end_key_required: true
    clear_keys: "*"
    timeout: 10s
    on_result:
      - homeassistant.event:
          event: esphome.keypad_code
          data:
            code: !lambda 'return x;'
```

### Component: `components/gk_nfc_tag/`

<details>
<summary><code>__init__.py</code></summary>

```python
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
```

</details>

<details>
<summary><code>gk_nfc_tag.h</code></summary>

```cpp
#pragma once

#include <string>
#include <vector>

#include "esphome/components/i2c/i2c.h"
#include "esphome/core/automation.h"
#include "esphome/core/component.h"

namespace esphome::gk_nfc_tag {

// Writes a Home Assistant tag URL to an ST25DV (only when it differs, to
// spare the EEPROM), then watches for a phone's RF field. The content is
// checked again after each phone leaves.
class GkNfcTag : public Component, public i2c::I2CDevice {
 public:
  void set_tag_id(const std::string &tag_id) { this->tag_id_ = tag_id; }
  Trigger<std::string> *get_tap_trigger() { return &this->tap_trigger_; }

  void setup() override;
  void loop() override;
  void dump_config() override;

 protected:
  void build_image_();
  void provision_(uint32_t now);
  void watch_field_(uint32_t now);

  enum class State : uint8_t { CHECK, WRITE, READY };

  std::string tag_id_;
  std::vector<uint8_t> image_;
  Trigger<std::string> tap_trigger_;
  State state_{State::CHECK};
  size_t offset_{0};
  uint32_t next_action_{0};
  uint32_t last_poll_{0};
  uint32_t last_field_{0};
  bool field_seen_{false};
  bool field_baseline_{false};
  bool verify_due_{false};
};

}  // namespace esphome::gk_nfc_tag
```

</details>

<details>
<summary><code>gk_nfc_tag.cpp</code></summary>

```cpp
#include "gk_nfc_tag.h"

#include <algorithm>
#include <cstring>

#include "esphome/core/hal.h"
#include "esphome/core/log.h"

namespace esphome::gk_nfc_tag {

static const char *const TAG = "gk_nfc_tag";

// ST25DV, I2C address 0x53: user memory and dynamic registers
static const uint16_t REG_EH_CTRL_DYN = 0x2002;
static const uint8_t BIT_FIELD_ON = 1 << 2;

static const size_t CHUNK = 16;
static const uint32_t WRITE_DELAY_MS = 30;  // EEPROM programming time per chunk
static const uint32_t RETRY_MS = 250;
static const uint32_t POLL_MS = 20;
static const uint32_t NEW_TAP_GAP_MS = 1500;  // field must be gone this long

static void add_record(std::vector<uint8_t> &out, uint8_t header, const std::string &type,
                       const std::string &payload) {
  out.push_back(header);
  out.push_back(type.size());
  out.push_back(payload.size());
  out.insert(out.end(), type.begin(), type.end());
  out.insert(out.end(), payload.begin(), payload.end());
}

void GkNfcTag::build_image_() {
  std::vector<uint8_t> msg;
  // URI record; prefix code 0x02 means "https://www."
  std::string uri(1, '\x02');
  uri += "home-assistant.io/tag/" + this->tag_id_;
  add_record(msg, 0x91, "U", uri);  // first record, short, well-known type
  // Android Application Records, matching what the HA app writes itself
  add_record(msg, 0x14, "android.com:pkg", "io.homeassistant.companion.android");
  add_record(msg, 0x54, "android.com:pkg", "io.homeassistant.companion.android.minimal");

  // Capability container, then an NDEF TLV and terminator
  this->image_ = {0xE1, 0x40, 0x3F, 0x00, 0x03, static_cast<uint8_t>(msg.size())};
  this->image_.insert(this->image_.end(), msg.begin(), msg.end());
  this->image_.push_back(0xFE);
}

void GkNfcTag::setup() { this->build_image_(); }

void GkNfcTag::loop() {
  const uint32_t now = millis();
  if (this->state_ == State::READY) {
    this->watch_field_(now);
  } else {
    this->provision_(now);
  }
}

void GkNfcTag::provision_(uint32_t now) {
  if (static_cast<int32_t>(now - this->next_action_) < 0)
    return;

  if (this->state_ == State::CHECK) {
    std::vector<uint8_t> current(this->image_.size());
    if (this->read_register16(0, current.data(), current.size()) != i2c::ERROR_OK) {
      this->status_set_warning();
      this->next_action_ = now + RETRY_MS;
      return;
    }
    if (current == this->image_) {
      ESP_LOGD(TAG, "Tag content verified");
      this->status_clear_warning();
      this->state_ = State::READY;
      return;
    }
    ESP_LOGI(TAG, "Writing tag content");
    this->offset_ = 0;
    this->state_ = State::WRITE;
    return;
  }

  const size_t len = std::min(CHUNK, this->image_.size() - this->offset_);
  if (this->write_register16(this->offset_, this->image_.data() + this->offset_, len) != i2c::ERROR_OK) {
    // Busy, for example because a phone is talking to the tag
    this->status_set_warning();
    this->next_action_ = now + RETRY_MS;
    return;
  }
  this->offset_ += len;
  this->next_action_ = now + WRITE_DELAY_MS;
  if (this->offset_ >= this->image_.size())
    this->state_ = State::CHECK;  // read back to verify
}

void GkNfcTag::watch_field_(uint32_t now) {
  if (now - this->last_poll_ < POLL_MS)
    return;
  this->last_poll_ = now;

  uint8_t value = 0;
  if (this->read_register16(REG_EH_CTRL_DYN, &value, 1) != i2c::ERROR_OK)
    return;  // never treat a failed read as a tap
  const bool field = (value & BIT_FIELD_ON) != 0;

  // A field already present at startup is not a new tap
  if (!this->field_baseline_) {
    this->field_baseline_ = true;
    if (field) {
      this->field_seen_ = true;
      this->last_field_ = now;
      this->verify_due_ = true;
    }
    return;
  }
  if (!field) {
    // A phone can also write to the tag, so check it again once it has left
    if (this->verify_due_ && now - this->last_field_ >= NEW_TAP_GAP_MS) {
      this->verify_due_ = false;
      this->state_ = State::CHECK;
    }
    return;
  }

  const bool new_tap = !this->field_seen_ || (now - this->last_field_ >= NEW_TAP_GAP_MS);
  this->field_seen_ = true;
  this->last_field_ = now;
  this->verify_due_ = true;
  if (new_tap) {
    ESP_LOGI(TAG, "Phone detected");
    this->tap_trigger_.trigger(this->tag_id_);
  }
}

void GkNfcTag::dump_config() {
  ESP_LOGCONFIG(TAG, "Garage keypad NFC tag:\n  Tag ID: %s", this->tag_id_.c_str());
  LOG_I2C_DEVICE(this);
}

}  // namespace esphome::gk_nfc_tag
```

</details>

## Security notes

- **PINs are stored as salted hashes**, never in plain text. But a PIN has at most 8 digits, so anyone who obtains the hashes (for example from a backup of your Home Assistant config) can recover the PINs quickly. Treat backups as sensitive.
- **The typed code travels in a Home Assistant event.** Anything that can listen to the event bus, including logs and developer tools, can see it.
- **There is no lockout.** A person standing at the keypad can keep guessing. The failure counter makes this visible, and you can build an alert from it, but nothing blocks it.
- **Phone taps rely on the user's Home Assistant login.** The tag URL is public, which is fine because only a scan from a signed-in user counts.
- Keep Wi-Fi and API secrets in `secrets.yaml`, out of any file you publish.

## Troubleshooting

| Symptom | Check |
|---|---|
| No keypad in the device list | The keypad must be adopted in the ESPHome integration first, and online. |
| Typing a PIN does nothing | Is **Allow the device to perform Home Assistant actions** on? Then open Developer tools → Events, listen to `esphome.keypad_code` and type a PIN. If no event appears, the problem is on the ESPHome side. |
| The event appears but the result stays empty | The event must include this keypad's `device_id`, and the PIN must belong to a Person added under **Configure**. |
| Phone tap shows `Unknown` | The tag ID in the integration must match `nfc_tag_id` exactly. The scanning user must be linked to a Person. |
| Phone doesn't react to the tag | Check NFC is on, hold the phone's NFC area against the antenna, and look for `Writing tag content` or errors in the ESPHome log. Make sure the antenna isn't on or behind metal. |
| `Tap` never shows Detected | Check the I2C wiring (SDA GPIO21, SCL GPIO22) and the log for I2C errors. The ST25DV answers at address `0x53`. |
| A Repairs warning says the firmware is out of step | The firmware and integration versions differ. Set the ESPHome package's `@v...` to the integration's version and flash. |
| A Repairs warning says the firmware version wasn't found | The device isn't running this firmware, or it was built without the `esphome: project:` block. Flash it from `esphome/garage-keypad.yaml`. |
| The sensors are on a separate device | Report this, with the device's page. The integration reuses the ESPHome device's identifiers to join it. |

## Limitations

- Not yet tested on a live Home Assistant instance or on hardware. In particular, the way the firmware version is read from the device page, and pinning the component by `ref: v${firmware_version}`, have not been tried against a real repository.
- The NFC tag image is written for the 4 Kbit ST25DV only.
- Battery reporting is not implemented.
- There is no lockout and no per-person schedule.
- One keypad is expected per tag ID. Several keypads work if each has its own tag ID and its own integration entry.

## Development

The access logic in `manager.py` (code validation, lockout, the phone-and-code rule, history) is unit tested without Home Assistant installed, using stubbed imports:

```
python -I tests/test_manager.py
```

Version consistency between the integration, the firmware and a tag:

```
python -I scripts/check_versions.py [v0.1.0]
```

To check the ESPHome configuration:

```
esphome config esphome/garage-keypad.yaml
```

To build the firmware from a local checkout instead of GitHub, swap the `external_components` block for the commented-out `type: local` one in `esphome/garage-keypad.yaml`.

Repository layout:

```
custom_components/garage_keypad/   the integration HACS installs
esphome/                       the keypad firmware (device YAML and gk_nfc_tag)
scripts/                       check_versions.py and bump_version.py
tests/                         unit tests
hacs.json                      HACS metadata
.github/workflows/             HACS, hassfest, tests, version check, release
```

### Publishing checklist

HACS reads the GitHub repository, so before adding it as a custom repository:

1. Put the contents of this folder at the **root** of its own GitHub repository (HACS needs `custom_components/` and `hacs.json` at the root).
2. Replace `OWNER` in `manifest.json`, `esphome/garage-keypad.yaml` and this README.
3. Set the repository description to: *Home Assistant integration for an ESPHome garage door keypad: PIN codes and NFC phone taps matched to Persons, with result, person and failure-count sensors.*
4. Add the topics `home-assistant`, `hacs`, `hacs-integration`, `esphome`, `nfc`, `keypad`, `garage-door`.
5. Add a license, and optionally your GitHub name to `codeowners` in `manifest.json`.
6. Push a tag `v0.1.0`. The release workflow checks that the tag, integration and firmware versions match, then creates the GitHub release, which is what HACS shows as the version. Later releases: see [Versioning](#versioning-firmware-and-integration-stay-in-step).

### Moving an existing ESPHome setup onto this repository

This is for a keypad that was first built with the firmware code kept inside your own ESPHome project (for example a local `components/gk_nfc_tag/` folder), and which you now want to run from this repository. The device keeps its name, entities and NFC content, so Home Assistant needs no changes.

**Before you touch ESPHome**

1. Publish this repository with `OWNER` replaced (see the [publishing checklist](#publishing-checklist)), and push the tag `v0.1.0`. The tag **must exist on GitHub**, because ESPHome fetches the firmware by tag.
2. Check ESPHome can reach the repository. A public repository works as is. A private one needs credentials in ESPHome's git source.

**Move your secrets first**

Add these to your ESPHome `secrets.yaml`. Your existing `wifi_ssid` and `wifi_password` stay as they are.

```yaml
api_encryption_key: "<the API key currently in your device YAML>"
ap_password: "<the fallback hotspot password currently in your device YAML>"
```

Reuse your **current** API key for the move. A new key makes Home Assistant lose the device, so you would have to re-adopt it. Change the key later, on purpose. If the old values were ever committed to git in plain text, treat them as exposed and rotate them once the move is done.

**Replace the device YAML**

Replace the whole contents of your device's YAML file with this stub:

```yaml
substitutions:
  name: garage-door-opener-key
  friendly_name: Garage Door Opener Keypad
  nfc_tag_id: "gk-front-garage-01"

packages:
  keypad: github://OWNER/ha-garage-keypad/esphome/garage-keypad.yaml@v0.1.0
```

- Keep `name` and `nfc_tag_id` **exactly** as they were. The device keeps its identity and its entity IDs, and the NFC chip is not rewritten.
- The package supplies everything else: the pins, keypad, Wi-Fi, API and the `gk_nfc_tag` component. Remove any old `external_components: type: local` block.
- The fallback hotspot is now named `Garage Keypad Fallback`. That is the only visible difference.

**Switch over**

1. Run **Validate** in the ESPHome dashboard (or `esphome config <your file>.yaml`). This fetches the package and the component from GitHub, so a wrong tag or an unreachable repository shows up here.
2. Run **Install** to flash the device over the air.
3. Confirm the keypad comes back online and that **Tap** and the keypad events still work.
4. **Only then** delete your local `components/gk_nfc_tag/` folder. If you delete it first and the fetch fails, you have no working copy left.
5. Install this integration from HACS at the **same version** (`v0.1.0`). The firmware and integration versions then match, and no Repairs warning appears.

**Day to day**

- **Updating:** change the `@v0.1.0` in the stub to the new tag, update the integration in HACS to the same version, and flash. See [Versioning](#versioning-firmware-and-integration-stay-in-step).
- **Developing the firmware:** a git package fetches the repository, so edits you haven't pushed and tagged are not picked up. For local work, build from a checkout of this repository, as described above (swap in the `type: local` `external_components` block in `esphome/garage-keypad.yaml`). This route has not been tested.
