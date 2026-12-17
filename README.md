# Garage Keypad for Home Assistant

A keypad-and-phone-tap entry system for a garage door, built from an ESP32, a numeric keypad and an NFC tag. People get in with a **code** typed at the keypad or by **holding their phone to the keypad**. Home Assistant decides who is allowed, using your **Persons**, and reports every attempt as an event, a sensor and a history log.

> **Status: early release (0.3.x).** The access logic is unit tested, and the keypad hardware and the Home Assistant integration have been tested end to end. The NFC tag chip and phone taps have **not yet been tested on real hardware**. Expect rough edges there, and please report them.

## Contents

- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Parts list](#parts-list)
- [Building the keypad](#building-the-keypad)
- [Installation](#installation)
- [Setting codes for people](#setting-codes-for-people)
- [Setting up phones](#setting-up-phones)
- [Testing that the keypad works](#testing-that-the-keypad-works)
- [Opening and closing the door](#opening-and-closing-the-door)
- [Entities and events](#entities-and-events)
- [Versioning](#versioning-firmware-and-integration-stay-in-step)
- [Security notes](#security-notes)
- [Troubleshooting](#troubleshooting)
- [Settings you can change](#settings-you-can-change)
- [Limitations](#limitations)
- [Development](#development)

## What it does

Two ways in, one set of rules:

| Way in | What the person does | Who Home Assistant says they are |
|---|---|---|
| **Keypad** | Types their 6-8 digit code, then `#` | The Person that code belongs to |
| **Phone tap** | Holds a phone with the Home Assistant app to the keypad's NFC tag | The Person linked to the Home Assistant user signed in on that phone |

For each person you can choose an **unlock rule**:

- **Phone or code** (default): either one lets them in.
- **Phone and code**: they need both, within 60 seconds of each other, in either order.

Every decision is recorded in a history log, shown by a dashboard card, and fired as an event so an automation can open the door.

Everything is set up in the Home Assistant UI. People with no Home Assistant login can still use the keypad: a Person with a code is enough.

## How it works

```
 Phone tap                                   Keypad
 ---------                                   ------
 Phone touches NFC tag                       Person types 123456#
        |                                           |
        v                                           v
 HA app opens the tag URL                    ESP32 sends event
 and fires "tag_scanned"                     "esphome.keypad_code"
 (carries the HA user)                       (carries the code)
        |                                           |
        +---------------------+---------------------+
                              v
                  Garage Keypad integration
              matches code / user to a Person,
              applies lockout and the unlock rule
                              |
        +---------------------+----------------------+
        v                     v                      v
  entities update      "garage_keypad_attempt"    history log
  (Access event,       "garage_keypad_access_     (dashboard card,
   Last authorized)     granted" events           CSV export)
```

**The ESP32 never decides anything.** It reports what happened (a code was typed, a phone is near), and Home Assistant decides. No codes are stored on the device.

### Keypad

1. The keypad collects up to 8 digits, ended with `#`. `*` clears what was typed. It gives up after 10 seconds. Pressing any of the letter keys `A`-`D` is a close request instead, with no code needed: see [Entities and events](#entities-and-events).
2. The ESP32 sends the code to Home Assistant as an `esphome.keypad_code` event.
3. The integration hashes the code and compares it with each Person's stored hash.

### Phone taps

1. On boot, the `gk_nfc_tag` ESPHome component writes a small NFC message into the ST25DV chip: the URL `https://www.home-assistant.io/tag/<your tag id>` plus Android app records that point at the Home Assistant app. It only rewrites the chip if the content differs, and checks it again after each phone leaves.
2. A phone held to the tag reads that URL. The Home Assistant companion app handles it and fires a `tag_scanned` event that carries **which user** did it.
3. The ESP32 separately notices the phone's radio field and sends an `esphome.keypad_nfc_tap` event. The integration learns the tag ID from this.
4. The integration checks that a phone really was at the keypad (a tap within the last 30 seconds), finds the Person linked to the scanning user, and applies the rules below.

**Why the tag ID is fixed.** A tag ID that changed every minute was considered and dropped. The chip's memory is rated for about a million writes, so frequent rewriting would wear it out, and the companion apps ask the user to approve every unfamiliar tag ID, so a changing ID would prompt constantly. The fixed ID is hard to abuse, because Home Assistant also requires the keypad to detect a phone at the same moment.

### Decision rules

| Situation | Result |
|---|---|
| Code matches a Person | `granted` (or `awaiting_second` if that Person's rule needs both) |
| Code matches nobody | `denied`, reason `unknown_code` |
| 5 wrong codes within 5 minutes | `locked_out` for 5 minutes. **All** codes are refused during this time, including correct ones. |
| Phone tap by a user linked to a Person | `granted` (or `awaiting_second`) |
| Phone tap, but **Phone tap** is switched off | `denied`, reason `phone_disabled` |
| Phone tap by a user with no Person | `denied`, reason `no_person` |
| Phone scanned but not at the keypad | `denied`, reason `phone_not_at_keypad` |
| Person's linked login is disabled or removed | `denied`, reason `login_inactive` |
| Second step of "phone and code" takes over 60 seconds | `denied`, reason `second_step_timeout` |

A Person's code must differ from everyone else's.

## Requirements

**Home Assistant**
- Home Assistant 2026.12.2 or newer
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
| ESP32 development board | A classic ESP32 board (the firmware targets `esp32dev`). Developed on a Denky32 (ESP32-WROOM-32) and built on a 30-pin ESP-32S / NodeMCU-style board with 15 pins per side. Any classic ESP32 board with the pins below free works. 38-pin boards have extra pins and a different layout, so follow the GPIO names, not the positions in the diagram. |
| 4x4 matrix keypad (16 keys, 8 pins) | The firmware's pin assignment was set up for the DEVMO 4x4 membrane keypad (8-pin tail, 2.54 mm pitch, adhesive back). A membrane pad is not weatherproof by itself: for outdoor use put it behind a sealed window inside the enclosure, or choose a sealed panel-mount matrix keypad. Digits `0`-`9`, `*`, `#` and `A`-`D` are used. |
| ST25DV NFC tag board | I2C dynamic NFC tag with antenna. The firmware is written for the 4 Kbit (512-byte) part, the ST25DV04K. Larger parts (16K/64K) need a different capability-container header, which is **not yet supported**. |
| Power supply | 5 V USB or a regulated supply for the ESP32 board. |
| Enclosure and wire | Keep the NFC antenna on the outer face and away from metal, which weakens the field. |
| Pull-up resistors (maybe) | 4.7 kΩ on SDA and SCL, only if your NFC board doesn't already have them. |

**Build supplies for the prototype**

| Item | Notes |
|---|---|
| Breadboard | A 400-point half-size board is enough. |
| Jumper wires | Male-to-male. If the keypad's tail ends in a socket (many do), push a male jumper into each socket, or use male-to-female wires. |
| Header pins and a soldering iron | For tag boards that come without headers. |
| USB data cable | For the first flash. Charge-only cables fail. |
| Multimeter with a continuity (beep) setting | To find which keypad wire is which. |

Not included: whatever actually opens your door (a relay, a smart opener, a cover entity). This project tells Home Assistant **who** is at the keypad. See [Opening and closing the door](#opening-and-closing-the-door).

## Building the keypad

Everything is 3.3 V logic. Build it on a breadboard first, test it, then move it into an enclosure.

### 1. Know your ESP32 board

The diagram below shows a 30-pin board with the antenna end at the top and the USB socket at the bottom. Pin names are GPIO numbers (D13 is GPIO13).

| Side | Pins, top to bottom |
|---|---|
| Left | EN, VP, VN, D34, D35, D32, D33, D25, D26, D27, D14, D12, D13, GND, VIN |
| Right | D23, D22, TX0, RX0, D21, D19, D18, D5, TX2, RX2, D4, D2, D15, GND, 3V3 |

`D12` is a boot-strapping pin, so the build avoids it. Boards from other makers can differ, so check your board's own silkscreen against these names before you wire.

### 2. The wiring diagram

![Wiring diagram: the keypad tail and the ST25DV tag board connected to a 30-pin ESP32](docs/images/wiring.svg)

**ST25DV NFC board**

| Board pin | ESP32 pin |
|---|---|
| VCC (may be labelled VIN or 3V3) | 3V3 |
| GND | GND |
| SDA | GPIO21 |
| SCL | GPIO22 |

Power the tag board from 3V3, never from 5 V.

**Keypad**

| Keypad line | ESP32 pin |
|---|---|
| Row 1 (keys 1 2 3 A) | GPIO4 |
| Row 2 (keys 4 5 6 B) | GPIO32 |
| Row 3 (keys 7 8 9 C) | GPIO33 |
| Row 4 (keys * 0 # D) | GPIO25 |
| Column 1 (keys 1 4 7 *) | GPIO26 |
| Column 2 (keys 2 5 8 0) | GPIO27 |
| Column 3 (keys 3 6 9 #) | GPIO14 |
| Column 4 (keys A B C D) | GPIO13 |

These are the pins in `esphome/garage-keypad.yaml`. If you use different pins, change them there.

### 3. Find which keypad wire is which

Keypad makers number the 8 tail pins differently, and the product listing rarely says. The common order is **R1 R2 R3 R4 C1 C2 C3 C4**, counted from one end of the tail, but which end is "pin 1" varies, and some keypads (Adafruit's, for one) put the columns first. Don't trust the numbering: test it, which takes a couple of minutes and needs no ESP32.

1. Set the multimeter to continuity (the beep symbol). Lay the keypad face up.
2. If the tail ends in a socket, push a male jumper into each socket and touch the probes to the jumper ends. Hold each key down firmly while you probe.
3. Work out the wires from these key presses:

| Hold this key | The pair that beeps is |
|---|---|
| `1` | Row 1 and Column 1 (you don't yet know which is which) |
| `2` | Row 1 and Column 2. The pin it shares with key `1` is **Row 1**, so the other pin from key `1` is **Column 1** |
| `3` | Row 1 and Column 3 |
| `A` | Row 1 and Column 4 |
| `4` | Row 2 and Column 1 |
| `7` | Row 3 and Column 1 |
| `*` | Row 4 and Column 1 |

4. Label each tail pin (masking tape works) R1 to R4 and C1 to C4, then wire it to the ESP32 pin in the table above.

If nothing beeps, switch the meter to resistance. An open key reads OL and a pressed key reads low, well under a few hundred ohms. If it is still open, press harder, or check the tail is seated.

If you would rather wire first and test later, the digits in the ESPHome log will tell you the same thing: see the next section.

### If your digits come out wrong

You can usually fix it in the YAML without moving wires. Press `1 2 3 4 5 6 7 8 9 0` and match what you see:

| Symptom | Cause | Fix |
|---|---|---|
| `5` types 9, `9` types 5, `4` and `#` swap, `1 2 3` type nothing, `B C D` type 3 2 1 | The row jumpers and the column jumpers are both in reverse order (common if the tail is counted from the wrong end) | Use the pin block below |
| `2` types 4, `3` types 7 (rows and columns exchanged) | Rows and columns are swapped | Swap the `rows:` and `columns:` lists in the YAML |

Pin block for the first symptom, in the `matrix_keypad:` section:

```yaml
  rows:
    - pin: GPIO13
    - pin: GPIO14
    - pin: GPIO27
    - pin: GPIO26
  columns:
    - pin: GPIO25
    - pin: GPIO33
    - pin: GPIO32
    - pin: GPIO4
```

After any change, check that every digit arrives as itself, that `#` submits and that `*` clears.

### 4. Build it in this order

Testing each part before adding the next means a fault points at the last thing you added.

1. **Seat the ESP32 across the breadboard's centre gap.** Most 30-pin boards leave one free hole beside each pin. If yours leaves none, use a second breadboard or wire to the header pins directly. Jumpers go in the same row as the pin they connect to.
2. **Flash it before wiring anything else.** Follow [Installation, step 1](#1-build-and-flash-the-keypad). The device should show online in Home Assistant. The log may show I2C errors for the missing tag chip. That is expected.
3. **Wire the keypad** from the table above, then do [Testing, step 2](#2-keys-reach-home-assistant). Fix any wrong digits before going further.
4. **Wire the tag board** (four wires). Reboot the ESP32 and check the log for `Writing tag content`, then `Tag content verified`. A second reboot should not rewrite it.
5. **Hold a phone to the tag** and carry on with [Setting up phones](#setting-up-phones) and the remaining tests.
6. **Point your door automation at a test switch first**, and only then at the real door.

### Enclosure and outdoor use

The enclosure is not part of this repository. Design it after you have the real parts in hand and can measure them. Things that matter:

- **Keep metal away from the tag antenna.** A metal keypad panel, screws or wall detune it and cut the range. Put the tag board behind a plastic section beside the keypad, not behind it, with a thin (about 1 to 3 mm) non-metallic wall in front.
- **Material.** PETG or ASA suits outdoors. Plain PLA softens in heat.
- **Sealing.** Use gaskets or sealant at the keypad panel, cable gland and lid. An IP65 keypad is only rated when properly mounted. A bare membrane keypad must sit inside the enclosure behind a sealed window, because a wet membrane can short keys. Pressing through a window feels softer, so test it.
- **Venting.** A small vent with a membrane plug avoids condensation around the ESP32.
- **Power.** Use a weatherproof 5 V supply or a low-voltage run from indoors. This project is low voltage only: leave mains wiring to someone qualified.
- **Mounting.** Put the tag where people naturally tap it and mark it with a clear icon.
- **Door safety.** The door's own safety features (auto-reverse, photo-eyes) are not part of this project. Keep them working.

If size, reliability or connectors become a problem, the next step is a custom PCB that carries the ESP32, the tag chip and a keypad connector.

## Installation

Do these in order.

### 1. Build and flash the keypad

The firmware lives in this repository, at the same version as the integration: [`esphome/garage-keypad.yaml`](esphome/garage-keypad.yaml). It sets up the keypad, the NFC tag and the events, and fetches its `gk_nfc_tag` component from this repository at the matching release tag.

1. In the ESPHome dashboard, create a new device and copy in the contents of `esphome/garage-keypad.yaml`.
2. Add the connection settings the file does not include: `wifi`, `api` (with an encryption key) and `ota`. [`esphome/secrets.example.yaml`](esphome/secrets.example.yaml) lists suitable secrets.
3. Choose your `nfc_tag_id` substitution (8-40 letters, digits, `-` or `_`).
4. Leave `firmware_version` alone. It must equal the integration's version, because it selects which release the component is fetched from.
5. Flash the ESP32. Watch the log: on first boot you should see `Writing tag content`, then `Tag content verified`.

### 2. Adopt the device in Home Assistant

1. Go to **Settings → Devices & services**. The keypad should appear under ESPHome. Add it with its encryption key.
2. Open the ESPHome entry, choose your device, press **Configure**, and turn on **Allow the device to perform Home Assistant actions**.

   Without this, the keypad's events never reach Home Assistant and nothing will happen when someone types a code.

### 3. Install this integration with HACS

1. In Home Assistant, open **HACS**.
2. Open the three-dot menu (top right) and choose **Custom repositories**.
3. Paste this repository's URL, set **Type** to **Integration**, and press **Add**.
4. Find **Garage Keypad** in HACS, press **Download**, then **restart Home Assistant**.

### 4. Add the integration

1. Go to **Settings → Devices & services → Add integration** and choose **Garage Keypad**.
2. Pick your keypad in **ESPHome keypad device**. The list shows only ESPHome devices.

There is only ever one Garage Keypad entry. Once it exists, it no longer appears in the Add integration list. To change the keypad later, open the entry's three-dot menu and choose **Reconfigure**.

The entry creates one **Garage Keypad** device with three entities: **Access** (an event), **Last authorized** (a sensor) and **Phone tap** (a switch). To remove a leftover device from an earlier version, open it and choose **Delete**. The live keypad device cannot be deleted this way.

## Setting codes for people

There is no Configure screen for codes. You set them from a **dashboard card**.

1. Open a dashboard and choose **Edit dashboard → Add card**.
2. Pick **Garage keypad access** from the list. If it is not listed, add it with YAML:

   ```yaml
   type: custom:garage-keypad-card
   title: Garage code   # optional
   ```

3. In the card, choose a **Person**, enter a **6-8 digit** code twice and press **Save code**. **Remove code** deletes it.

If the card is missing, hard-refresh the browser (Ctrl+F5). The integration registers the card file itself, so you do not add a Lovelace resource.

**Who can do what**

- Admins can set or remove a code for any Person, and see the **Unlock rule** (phone or code, or phone and code) and the **Phone tap enabled** toggle.
- Other users see only the Person linked to their own login, and can set or remove only that code. They are limited to 5 code changes per hour.
- A code cannot match another Person's code. The card shows "Choose a different code".

**For phone taps**, the Person must be linked to a Home Assistant user: **Settings → People →** the Person **→ Allow person to login**. The rule **Phone and code** needs a login, and saving it for a Person without one fails.

**Access history card.** To see every attempt, add:

```yaml
type: custom:garage-keypad-history-card
```

Admins see everyone's attempts and can export them to CSV. Other users see only their own.

## Setting up phones

Phone tap needs each person to approve the tag once on their own phone.

1. Sign in to the Home Assistant app as yourself, make sure the phone is unlocked and (on Android) that NFC is on.
2. Hold the phone to the tag.
3. When the app asks about the unfamiliar tag, choose **Allow always**. If you choose "Allow once", the app asks every time.
4. If the approval takes more than 30 seconds, tap again. A scan only counts if it arrives within 30 seconds of the keypad seeing the phone.

| Phone | How to tap |
|---|---|
| Android | Unlock the phone, with NFC on, and hold it to the tag. |
| iPhone (XS or XR and newer) | Wake the screen, hold the top of the phone to the tag, and tap the notification. |

Older iPhones can't read tags in the background, so those people should use a code.

**Example: "phone and code".** Alex's rule is **Phone and code**. Alex types the code and `#`, then taps the phone within 60 seconds. The history shows `awaiting_second`, then `granted`. The reverse order works too.

## Testing that the keypad works

Work through these in order. Each step proves one more link in the chain, so the first one that fails tells you where to look. Do them next to the keypad, with Home Assistant open on your phone or laptop.

### Before you start

- Create a **throwaway test code** for yourself in the card, such as `246810`. Do not use a real code, because step 2 shows typed codes in plain text.
- If you have an automation that opens the door, **disable it** for the test, so a successful code does not open the garage.

### 1. The device is online

1. Open the keypad's ESPHome device page. **Status** should be `Connected` and **WiFi Signal** should have a value.
2. In the ESPHome log, you should have seen `Writing tag content` then `Tag content verified` after the last flash.

### 2. Keys reach Home Assistant

1. Go to **Developer tools → Events**. Under **Listen to events**, enter `esphome.keypad_code` and press **Start listening**.
2. At the keypad, type `1234` then `#`.
3. An event should appear with `code: "1234"` and the keypad's `device_id`.

If nothing appears, no digit is reaching Home Assistant. Check that **Allow the device to perform Home Assistant actions** is on, and read [Troubleshooting](#troubleshooting). If some keys type the wrong digit or nothing, see [If your digits come out wrong](#if-your-digits-come-out-wrong).

Also confirm the other keys behave:

| Type | Expected |
|---|---|
| `12*34#` | The `*` clears, and the event carries `34`. |
| `12A3#` | The code ignores the letter, so the event carries `123`. The `A` also sends a close request (`esphome.keypad_close`), so keep your door automation off while testing. |
| `A` on its own | No code is sent. An `esphome.keypad_close` event arrives instead. Repeat for `B`, `C` and `D`. |
| `123` then wait 10 seconds | Nothing is sent. |

### 3. A correct code is granted

1. Under **Listen to events**, enter `garage_keypad_attempt` and press **Start listening**.
2. Type your test code and `#`.
3. An event should arrive with `result: granted`, `methods: [code]` and your name.
4. On the keypad's **Garage Keypad** device, **Last authorized** now shows your name, and the **Access** event entity shows `granted`.
5. The history card shows the attempt.

If you get `denied` with `unknown_code`, the code was not saved for that Person, or you mistyped it. Check the card shows the Person has a code.

### 4. A wrong code is denied

Type a wrong code, such as `000000#`. You should get `result: denied` with `reason: unknown_code`, and **Last authorized** does not change.

### 5. A phone tap is detected by the keypad

1. Listen to `esphome.keypad_nfc_tap`.
2. Hold the back of your phone against the NFC antenna.
3. An event should arrive with your `tag_id`.

If it does not, check NFC is on, the antenna is not against metal, and the I2C wiring (SDA GPIO21, SCL GPIO22). The ST25DV answers at address `0x53`.

### 6. A phone tap is granted

1. Make sure your Person is linked to your Home Assistant login and **Phone tap** is on.
2. Listen to `garage_keypad_attempt`.
3. Hold the phone to the keypad, with the Home Assistant app signed in as you.
4. An event should arrive with `result: granted` and `methods: [phone]`.

Reasons you may see instead are listed in [Decision rules](#decision-rules). The common ones: `no_person` (your login is not linked to a Person), `phone_not_at_keypad` (the app reported the scan but the keypad did not see your phone), `phone_disabled` (the **Phone tap** switch is off).

### 7. The "phone and code" rule

1. As an admin, set your Person's **Unlock rule** to **Phone and code**.
2. Type your code. The result is `awaiting_second`, not `granted`.
3. Within 60 seconds, tap your phone. The result is now `granted` with `methods: [code, phone]`.
4. Try it again but wait over 60 seconds: you get `denied` with `second_step_timeout`.
5. Set the rule back to **Phone or code** if that is what you want.

### 8. Lockout

Do this last, because it blocks the keypad for 5 minutes.

1. Type a wrong code 5 times within 5 minutes.
2. The fifth gives `result: locked_out` with `reason: too_many_failures`.
3. Type your **correct** code. It is still refused (`locked_out`, reason `locked_out`).
4. Wait 5 minutes, or reload the integration (the entry's three-dot menu, **Reload**), then confirm your correct code works again.

### 9. Your automation

Turn your door automation back on and test it with a granted code. See [Opening and closing the door](#opening-and-closing-the-door).

## Opening and closing the door

The integration decides who is allowed. It does not move the door itself, because that depends on your opener. Two ready-made blueprints do it for you.

### Blueprints (easiest)

| Blueprint | What it does |
|---|---|
| **Garage Keypad - Open garage door** | Opens the door when the keypad grants access (a valid code or phone tap) |
| **Garage Keypad - Close garage door** | Closes the door when someone presses `A`, `B`, `C` or `D` on the keypad. No code is needed. |

1. The integration copies both blueprints into your `config/blueprints/automation/garage_keypad/` folder when Home Assistant starts, so after you install or update it and restart they are already listed. If you edit one of those files, or import your own copy, the integration leaves it alone. If they are not listed, import each one with its button, or go to **Settings → Automations & scenes → Blueprints → Import blueprint** and paste its URL:
   - Open: [![Import the open blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FDarkMatterProductions%2Fgarage-keypad%2Fblob%2Fmain%2Fcustom_components%2Fgarage_keypad%2Fblueprints%2Fautomation%2Fgarage_keypad%2Fopen_garage_door.yaml)
   - Close: [![Import the close blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FDarkMatterProductions%2Fgarage-keypad%2Fblob%2Fmain%2Fcustom_components%2Fgarage_keypad%2Fblueprints%2Fautomation%2Fgarage_keypad%2Fclose_garage_door.yaml)
2. Go to **Settings → Automations & scenes → Create automation → Use a blueprint** and pick one.
3. Choose the keypad's **Access** event entity and your door. A **cover** is opened or closed. A **switch** is toggled, as most openers use one button.
4. Choose a **Door sensor**. The close blueprint requires one and only closes a door the sensor reports as open, so a close key can never open a closed door. For the open blueprint it is optional, but with a switch you should set it: without one, a granted attempt while the door is open would toggle it **closed**.

The blueprints use the `event.received` trigger, so they need a Home Assistant version that has it.

### Writing your own

Every granted attempt fires a `garage_keypad_access_granted` event, and every close key press fires `garage_keypad_close`, so one automation each does it:

```yaml
alias: Open the garage for the keypad
triggers:
  - trigger: event
    event_type: garage_keypad_access_granted
actions:
  - action: cover.open_cover      # or button.press, switch.turn_on, ...
    target:
      entity_id: cover.garage_door
```

To restrict it, add a condition. For example, only for codes typed at the keypad:

```yaml
conditions:
  - condition: template
    value_template: "{{ trigger.event.data.methods == ['code'] }}"
```

or only for one person:

```yaml
conditions:
  - condition: template
    value_template: "{{ trigger.event.data.name == 'Alice' }}"
```

To be told about every refused attempt, listen to `garage_keypad_attempt` instead:

```yaml
alias: Garage keypad denied
mode: queued
triggers:
  - trigger: event
    event_type: garage_keypad_attempt
conditions:
  - condition: template
    value_template: "{{ trigger.event.data.result in ['denied', 'locked_out'] }}"
actions:
  - action: notify.notify
    data:
      title: "Garage keypad"
      message: >
        {{ trigger.event.data.result }}
        ({{ trigger.event.data.reason }})
        {{ trigger.event.data.name or 'unknown' }}
```

**Never open the door from the `tag_scanned` event.** That is the raw phone scan. It skips every check this system performs, including whether the keypad saw the phone.

## Entities and events

### Entities (created by this integration)

All three are on the **Garage Keypad** device.

| Entity | What it shows |
|---|---|
| **Access** (event) | One event per decision, of type `granted`, `denied`, `locked_out`, `awaiting_second` or `close` |
| **Last authorized** (sensor) | The name of the last Person let in. Attributes: `person_entity_id`, `methods`, `used_at`. Kept across restarts. |
| **Phone tap** (switch) | On: phones can authorize people. Off: phone scans are denied. Only admins can change it by hand. Automations can change it freely. |

### Entities from the ESPHome device

| Entity | Values |
|---|---|
| Status | The device's connection state |
| WiFi Signal | Signal strength |

### Events

| Event | Direction | Data |
|---|---|---|
| `esphome.keypad_code` | keypad → Home Assistant | `code`, `device_id` |
| `esphome.keypad_nfc_tap` | keypad → Home Assistant | `tag_id`, `device_id` |
| `esphome.keypad_close` | keypad → Home Assistant | `device_id`. Sent when `A`, `B`, `C` or `D` is pressed. |
| `tag_scanned` | Home Assistant app → Home Assistant | `tag_id`, `device_id` of the phone, and the scanning user in the event context |
| `garage_keypad_attempt` | integration → your automations | One for **every** decision and close key press. See below. |
| `garage_keypad_access_granted` | integration → your automations | The same data, for granted decisions only |
| `garage_keypad_close` | integration → your automations | The same data, for close key presses only. It needs no code, so use it to close the door. |

The data on `garage_keypad_attempt` and `garage_keypad_access_granted`:

| Field | Meaning |
|---|---|
| `time` | When it happened |
| `result` | `granted`, `denied`, `locked_out`, `awaiting_second` or `close` |
| `methods` | `["code"]`, `["phone"]`, or both in the order used. `["keypad"]` for `close`. |
| `reason` | Why it was not granted, or empty. See [Decision rules](#decision-rules). |
| `person_id`, `person_entity_id`, `name`, `user_id` | The Person, or empty if unknown |

## Versioning: firmware and integration stay in step

The firmware and the integration are one product with one version number. A change to what the keypad sends or what the integration expects ships as a new release of both.

- **One version, four places.** `manifest.json` and `const.py` (the integration), `firmware_version` in `esphome/garage-keypad.yaml` (the firmware), and the release tag (`v0.3.0`) must be identical. `scripts/check_versions.py` fails the build if they differ, and the release workflow refuses to publish a tag that doesn't match.
- **The firmware pulls its component at its own version.** It fetches `gk_nfc_tag` from this repository at `v${firmware_version}`, never from a moving branch.
- **The integration does not check the firmware version.** Update both together.

**To release a new version** (maintainers). Releases go through a pull request:

1. `python scripts/bump_version.py 0.2.4` sets the manifest, `const.py` and firmware together.
2. Commit on a branch and open a pull request. CI checks the versions and runs the tests.
3. After it is merged, tag the merge commit on `main` and push the tag: `git tag -a v0.2.4 -m "v0.2.4" && git push origin v0.2.4`. This starts the release workflow, which creates the GitHub release that HACS shows as the version.

**To update your installation:**

1. In HACS, update **Garage Keypad** to the new release, then restart Home Assistant.
2. In your ESPHome project, set `firmware_version` to the same version, then **Install** the device.

## Security notes

- **Codes are stored as salted scrypt hashes**, never in plain text. But a code has at most 8 digits, so anyone who obtains the hashes (for example from a backup of your Home Assistant config) can recover the codes quickly. Treat backups as sensitive.
- **The typed code travels in a Home Assistant event.** Anything that can listen to the event bus, including Developer tools and logs, can see it.
- **There is a lockout.** 5 wrong codes within 5 minutes block the keypad for 5 minutes, for everyone. It also means someone can lock your family out by guessing at the keypad.
- **Phone taps rely on the user's Home Assistant login.** The tag URL is public, which is fine because only a scan from a signed-in user's phone app counts, and only if the keypad also saw a phone.
- Only administrators can switch **Phone tap** off by hand, because turning it off lets "phone and code" people in with a code alone.
- Keep Wi-Fi and API secrets in `secrets.yaml`, out of any file you publish.

## Troubleshooting

| Symptom | Check |
|---|---|
| Garage Keypad is not in the Add integration list | If an entry already exists, it is hidden on purpose (one entry only). Look for it under **Devices & services**. Otherwise check that HACS downloaded it into `custom_components/garage_keypad`, that you restarted, and the Home Assistant log for `garage_keypad`. |
| No keypad in the device list | The keypad must be adopted in the ESPHome integration first, and online. |
| Some keys type the wrong digit, or nothing | See [If your digits come out wrong](#if-your-digits-come-out-wrong). |
| Typing a code does nothing | Is **Allow the device to perform Home Assistant actions** on? Then listen to `esphome.keypad_code` in Developer tools → Events and type a code. If no event appears, the problem is on the ESPHome side. |
| The event appears but the result is `denied` / `unknown_code` | The code must belong to a Person (set it in the card), and the keypad must be the device chosen in the integration entry. Events from other ESPHome devices are ignored. |
| Every code is refused | You may be locked out. Wait 5 minutes or reload the integration. |
| Phone tap gives `no_person` | The scanning user must be linked to a Person. |
| Phone tap gives `phone_not_at_keypad` | The app reported the scan but the keypad did not see a phone within 30 seconds. Check `esphome.keypad_nfc_tap` fires when you tap. |
| Phone tap gives `phone_disabled` | The **Phone tap** switch is off. |
| Nothing happens on a phone tap | The scan only counts if it comes from the Home Assistant app on that user's phone. Check NFC is on and the app is signed in. |
| Phone doesn't react to the tag | Hold the phone's NFC area against the antenna, and look for `Writing tag content` or errors in the ESPHome log. Make sure the antenna isn't on or behind metal. |
| `esphome.keypad_nfc_tap` never fires | Check the I2C wiring (SDA GPIO21, SCL GPIO22) and the log for I2C errors. The ST25DV answers at address `0x53`. |
| The card is not in the card list | Hard-refresh the browser and confirm the integration has been added. |
| A leftover device can't be deleted | Update to 0.2.2 or newer. The live Garage Keypad device itself cannot be deleted; remove the integration entry instead. |

## Settings you can change

These are constants in `custom_components/garage_keypad/const.py`. Editing them means keeping your own copy of the integration, because a HACS update replaces the file.

| Setting | Value |
|---|---|
| Code length | 6 to 8 digits |
| A phone scan is accepted after the keypad detects a phone | 30 seconds |
| How long a scan waits for a late detection message | 3 seconds |
| The same person's repeated phone scans are ignored for | 5 seconds |
| Time allowed between the two steps of "phone and code" | 60 seconds |
| Wrong codes before a lockout | 5 within 300 seconds |
| Lockout length | 300 seconds |
| Code changes by a non-admin | 5 per hour |
| History kept | newest 2000 entries |

## Limitations

- The NFC tag image is written for the 4 Kbit ST25DV only.
- Battery reporting is not implemented.
- There is no per-person schedule.
- One keypad is supported: the integration allows a single entry.
- The access history keeps the newest 2000 entries.

## Development

The access logic in `manager.py` (code validation, lockout, the phone-and-code rule, history) is unit tested without Home Assistant installed, using stubbed imports:

```
python -I tests/test_manager.py
```

Version consistency between the manifest, `const.py`, the firmware and a tag:

```
python -I scripts/check_versions.py [v0.3.0]
```

To check the ESPHome configuration:

```
esphome config esphome/garage-keypad.yaml
```

To build the firmware from a local checkout instead of GitHub, swap the `external_components` block for the commented-out `type: local` one in `esphome/garage-keypad.yaml`.

Repository layout:

```
custom_components/garage_keypad/   the integration HACS installs
esphome/                           the keypad firmware (device YAML and gk_nfc_tag)
scripts/                           check_versions.py and bump_version.py
tests/                             unit tests
hacs.json                          HACS metadata
.github/workflows/                 hassfest, tests, version check, release
```
