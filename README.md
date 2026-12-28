# Garage Keypad for Home Assistant

A keypad-and-phone-tap entry system for a garage door, built from an ESP32, a numeric keypad and an NFC tag. People get in with a **code** typed at the keypad or by **holding their phone to the keypad**. Home Assistant decides who is allowed, using your **Persons**, and reports every attempt as an event, a sensor and a history log.

> **Status: early release (0.2.x).** The access logic is unit tested. Expect rough edges on first use, and please report them.

## Contents

- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Parts list](#parts-list)
- [Wiring](#wiring)
- [Keypad hardware](#keypad-hardware)
  - [Membrane keypad: DEVMO uredset-246](#membrane-keypad-devmo-uredset-246-the-model-used-in-this-documentation)
  - [Converting a Chamberlain/LiftMaster keypad board](#converting-a-chamberlainliftmaster-keypad-board)
- [Battery and sleep](#battery-and-sleep)
- [Installation](#installation)
- [Setting codes for people](#setting-codes-for-people)
- [Testing that the keypad works](#testing-that-the-keypad-works)
- [Opening and closing the door](#opening-and-closing-the-door)
- [Entities and events](#entities-and-events)
- [Versioning](#versioning-firmware-and-integration-stay-in-step)
- [Security notes](#security-notes)
- [Troubleshooting](#troubleshooting)
- [Limitations](#limitations)
- [Development](#development)

## What it does

Two ways in, one set of rules:

| Way in | What the person does | Who Home Assistant says they are |
|---|---|---|
| **Keypad** | Types their 6-8 digit code, then `#` | The Person that code belongs to |
| **Phone tap** | Holds a phone with the Home Assistant app to the keypad's NFC tag (needs the optional NFC board) | The Person linked to the Home Assistant user signed in on that phone |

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

1. The keypad collects up to 8 digits, ended with `A` (Enter) or `#`. `*` clears what was typed. It gives up after 10 seconds. Pressing `A` with nothing typed is a close request, and so is pressing `B`, `C` or `D`, with no code needed: see [Events](#events).
2. The ESP32 sends the code to Home Assistant as an `esphome.keypad_code` event.
3. The integration hashes the code and compares it with each Person's stored hash.

### Sleep and wake

The keypad sleeps between uses to save battery. See [Battery and sleep](#battery-and-sleep) for the details.

- **A key press wakes it**, and that key counts as the first key of the code. The keypad then reconnects to Wi-Fi, which takes a few seconds. Keys typed in the meantime are kept.
- It goes back to sleep **10 seconds** after the last key press or after it connects to Home Assistant, whichever is later.
- **A phone tap needs a key press first.** Press `*` or a digit to wake it, then tap. Do not use `A`-`D`, which send a close request.
- Nothing can wake it over Wi-Fi, and USB data cannot wake it either. See [Updating and watching the log](#updating-and-watching-the-log) for what keeps it awake.

### Updating and watching the log

Two things keep the keypad awake so you have time to work on it:

- **Power-on or a reset starts a service session.** Opening the USB serial port from ESPHome (a log, or an upload over USB) resets most boards, and so do the reset button and plugging in the battery. After any of these the keypad stays awake for `service_time` (5 minutes by default). Set the `service_time` substitution to `0s` to turn this off. The log says `Started by power-on or a reset. Staying awake for 300 s...`. A reset after an over-the-air update does the same.
- **A second connection keeps it awake.** Home Assistant is one connection. While anything else stays connected for 3 seconds or more, such as the ESPHome log viewer or an upload over Wi-Fi, the keypad stays awake, and goes back to sleep `awake_time` after the last one leaves. The short status checks the ESPHome dashboard makes do not count. To use this, press a key to wake it and connect right away.

A keypad that is asleep still cannot be reached over Wi-Fi. If your board does not reset when the USB port opens, press a key and connect within 10 seconds, or hold a key while you start the upload.

### Phone taps

1. On boot, the `gk_nfc_tag` ESPHome component writes a small NFC message into the ST25DV chip: the URL `https://www.home-assistant.io/tag/<your tag id>` plus Android app records that point at the Home Assistant app. It only rewrites the chip if the content differs, and checks it again after each phone leaves.
2. A phone held to the tag reads that URL. The Home Assistant companion app handles it and fires a `tag_scanned` event that carries **which user** did it.
3. The ESP32 separately notices the phone's radio field and sends an `esphome.keypad_nfc_tap` event. The integration learns the tag ID from this.
4. The integration checks that a phone really was at the keypad (a tap within the last 30 seconds), finds the Person linked to the scanning user, and applies the rules below.

### Decision rules

| Situation | Result |
|---|---|
| Code matches a Person | `granted` (or `awaiting_second` if that Person's rule needs both) |
| Code matches nobody | `denied`, reason `unknown_code` |
| 5 wrong codes within 5 minutes | `locked_out` for 30 seconds. **All** codes are refused during this time, including correct ones. |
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
| ESP32 development board | Developed on a Denky32 (ESP32-WROOM-32). Any ESP32 board with the pins below free works. |
| Keypad | A 4x4 matrix keypad. See [Keypad hardware](#keypad-hardware) for the model used in this documentation and for converting a Chamberlain/LiftMaster keypad board. |
| ST25DV NFC tag board (optional) | Needed only for phone taps. Without it, codes still work. I2C dynamic NFC tag with antenna. The firmware is written for the 4 Kbit (512-byte) part, the ST25DV04K. Larger parts (16K/64K) need a different capability-container header, which is **not yet supported**. |
| Power supply | 5 V USB or a regulated supply for the ESP32 board. |
| Enclosure and wire | Keep the NFC antenna on the outer face and away from metal, which weakens the field. |
| Pull-up resistors (maybe) | 4.7 kΩ on SDA and SCL, only if your NFC board doesn't already have them. |

Not included: whatever actually opens your door (a relay, a smart opener, a cover entity). This project tells Home Assistant **who** is at the keypad. See [Opening and closing the door](#opening-and-closing-the-door).

## Wiring

All logic is 3.3 V. The keypad is wired as described in [Keypad hardware](#keypad-hardware).

### NFC tag (optional)

Only needed for phone taps. Skip it if you only want codes. The firmware still runs without the board, but the log shows NFC warnings.

**ST25DV NFC board**

| Board pin | ESP32 pin |
|---|---|
| VCC | 3V3 |
| GND | GND |
| SDA | GPIO21 |
| SCL | GPIO22 |

## Keypad hardware

Two keypads are documented. The first is the model the rest of this documentation assumes. The second shows how to turn a Chamberlain/LiftMaster keypad board into a matrix keypad with the same pins.

### Membrane keypad: DEVMO uredset-246 (the model used in this documentation)

| Part | Notes |
|---|---|
| 4x4 matrix keypad (16 keys, 8 pins) | Choose a weatherproof one for outdoor use. Only `0`-`9`, `*` and `#` are used. |

**Wiring.** Keypad makers order the 8 pins differently, so find the rows and columns with a multimeter's continuity test: press a key and see which two pins connect.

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

If you use different pins, change the `row1_pin` to `col4_pin` substitutions at the top of the ESPHome file. To sleep, the pins must be among GPIO 0, 2, 4, 12, 13, 14, 15, 25, 26, 27, 32 and 33.

### Converting a Chamberlain/LiftMaster keypad board

This turns a Chamberlain/LiftMaster keypad circuit board (`014D0974C`) into a passive 4x4 matrix keypad. It replaces the DEVMO membrane keypad. The original rubber buttons keep working, and all eight signal wires attach to the **back** of the board.

The keypad is input only. It sends what was typed to Home Assistant, which holds the codes and decides what happens. The NFC tag board is not affected: wire it as in [NFC tag (optional)](#nfc-tag-optional) if you want phone taps.

![Front of the board](docs/images/chamberlain-keypad/01-front.jpg)

#### 1. Parts

**Electronics**

| Part | Identifier | Qty | Notes |
|---|---|---|---|
| Keypad circuit board | Chamberlain/LiftMaster PCB `014D0974C` (silkscreen also shows `.TSM`, `.TSK`, `.BSK`, `.BSM`, `.BOT`) | 1 | 14 switch pads `S1`-`S14`. Keep the rubber button mat. |
| ESP32 development board | ESP-32S / NodeMCU style, ESP-WROOM-32, 30 pins. [Amazon B086MJGFVV](https://www.amazon.com/dp/B086MJGFVV) | 1 | 15 pins per side. |
| Battery charger and 5 V boost | Adafruit PowerBoost 1000C, Adafruit product `2465`. Purchase link used: [Amazon B0HS9BM17C](https://www.amazon.com/buy-for-me/product/B0HS9BM17C) | 1 | Check that the board you receive matches the Adafruit part. |
| Battery | Single-cell 3.7 V LiPo/Li-ion with protection circuit and 2-pin JST-PH plug. No part number chosen. | 1 | The PowerBoost does not work without a battery. |
| Signal wire | [Amazon B07TX6BX47](https://www.amazon.com/dp/B07TX6BX47) | 8 runs | About 30 AWG is right for the scraped traces. |
| Power wire | 22 AWG or heavier | 2 runs | For 5V and GND. Keep short. |
| 5 V USB supply and micro-USB cable | 2 A rated | 1 | Charges the battery. |
| USB data cable for the ESP32 | Match the board's socket | 1 | For the first flash. |

**Tools and consumables**

- Fine-tip soldering iron, thin solder and flux
- Desoldering braid, plus hot air or a second iron for `U1`
- Hobby knife
- Multimeter with continuity (beep) mode
- Hot glue or UV-curing solder mask
- Magnifier

**Parts on the board that matter**

| Designator | What it is | Action |
|---|---|---|
| `U1` | Microchip 14-pin microcontroller | Remove |
| `D1`-`D4` | SOT-23 dual diodes (key steering) | Remove |
| 9 V battery leads | Red and black wires at the `+` / `-` end | Remove |
| `S1`-`S14` | Switch contact pads (front) | Keep, keep clean |
| `TP6`-`TP13` | Test points used as matrix lines | Wire to these nets |
| `LED1`-`LED6` | Backlight LEDs | Leave. Not used. |
| Other `R`, `C`, `Q`, `L`, `X1`, `D5`, `D6` positions | Original radio and support circuit | Leave |

#### 2. Remove the original electronics

Disconnect the 9 V battery first. Then remove the parts boxed in yellow.

![Parts to remove](docs/images/chamberlain-keypad/02-back-remove.jpg)

Lift surface-mount parts only once the solder has melted on every leg, or the pad tears off. The finished board looks like this:

![Back after removal](docs/images/chamberlain-keypad/03-back-after.jpg)

#### 3. How the switch matrix works

Hold the board with the `+` / `-` end at the bottom. `r` is the physical row from the top (`r0` is the top bar, `r5` the bottom bar), `s` is the switch number, and `t` / `b` is the top or bottom contact of that switch. For example, `r1s2t` is row 1, switch `S2`, top contact.

| Group | Test point | Connected switch contacts | Role |
|---|---|---|---|
| 1 | `TP7` | r0s14t, r1s2b, r2s6b, r4s10b | Column |
| 2 | `TP10` | r0s14b, r5s13t | Row |
| 3 | `TP13` | r1s1t, r1s2t, r1s3t, r2s4t | Row |
| 4 | `TP6` | r1s1b, r2s5b, r3s9t, r5s13b | Column |
| 5 | `TP9` | r2s4b, r3s8b, r4s12t | Column |
| 6 | `TP12` | r3s7t, r3s8t, r2s5t, r2s6t | Row |
| 7 | `TP8` | r3s7b, r1s3b, r4s11b | Column |
| 8 | `TP11` | r4s11t, r3s9b, r4s10t, r4s12b | Row |

Each switch appears once as `t` and once as `b`, so every button joins exactly one row to one column.

![Switch matrix](docs/images/chamberlain-keypad/05-matrix.png)

The assignment of `0`-`9`, `*`, `#` to the pads assumes the usual phone layout. Step 7 checks it.

#### 4. Wire the back of the board

| Test point | ESP32 pin | Matrix line | Firmware entry |
|---|---|---|---|
| `TP13` | D4 | Row 1 | `GPIO4` |
| `TP12` | D32 | Row 2 | `GPIO32` |
| `TP11` | D33 | Row 3 | `GPIO33` |
| `TP10` | D25 | Row 4 | `GPIO25` |
| `TP6` | D26 | Column 1 | `GPIO26` |
| `TP7` | D27 | Column 2 | `GPIO27` |
| `TP8` | D13 | Column 3 | `GPIO13` |
| `TP9` | D14 | Column 4 | `GPIO14` |

Columns 3 and 4 are the other way round from the membrane keypad's wiring in [Wiring](#wiring). On a board built with `TP8` on D14 and `TP9` on D13, the keys of columns 3 and 4 swapped places (`S3` and `S4`, `S7` and `S8`, `S11` and `S12`). Step 6 sets the pins to match this table, so the membrane keypad keeps the pins in the shipped file.

![Back-side wiring](docs/images/chamberlain-keypad/04-back-wiring.jpg)

The back view is mirrored left to right compared with the front. The test points are labelled on the front only; the circles above mark where each one comes through, and all eight were verified on this board.

**Soldering steps**

1. Disconnect all power.
2. Confirm the spot: one probe on the front test point, the other on the circled point on the back. If the back is covered in green mask, scrape first, then probe.
3. Scrape a few millimetres of mask with light strokes until bright copper shows. Any point along the same trace works, so pick one with room. Do not cut the trace or touch its neighbours.
4. Flux and tin the copper.
5. Tin the wire end, then join it with a quick touch of the iron.
6. Anchor the wire with hot glue or UV mask a short way from the joint. Scraped traces tear off easily.
7. Check again: the wire end beeps to its own front test point and to none of the other seven.

Example check for the `TP13` wire: it should beep to the front `TP13`, stay silent against `TP12`, and beep to `TP6` only while you hold button `1` down (the rubber pad may read as a high resistance on ohms mode instead of beeping).

#### 5. Power

![Power wiring](docs/images/chamberlain-keypad/06-power.png)

| PowerBoost 1000C | Connects to |
|---|---|
| Micro-USB socket | 5 V USB supply (charging **input**) |
| `BAT` (JST) | LiPo battery. Check polarity against the silkscreen before plugging in. |
| `5V` | ESP32 `VIN` |
| `GND` | ESP32 `GND` |

`EN`, `LBO` and `VS` stay unconnected. Never wire `LBO` straight to an ESP32 pin: it sits at battery voltage.

Cautions:

- **Flashing:** disconnect the PowerBoost `5V` wire before plugging USB into the ESP32, so the two supplies never meet. A Schottky diode in the `5V` line (anode at the PowerBoost) is an alternative.
- **Cold:** lithium cells must not be charged below about 0 C. Plan for that if the enclosure is outdoors.
- **Heat:** the charger chip can get very hot. Keep it away from the battery and give it air.
- **Battery placement:** nothing should be able to crush or puncture it.

This power arrangement comes from Adafruit's [PowerBoost 1000C guide](https://learn.adafruit.com/adafruit-powerboost-1000c-load-share-usb-charge-boost).

#### 6. Firmware

Start from [`esphome/garage-keypad.yaml`](esphome/garage-keypad.yaml) and follow [Installation](#installation). **Change three lines** in the `substitutions` at the top (or add them to the `substitutions` of your own device file): the key map, and the two column pins that this keypad wires the other way round from the shipped file.

```yaml
substitutions:
  col3_pin: "13"                    # was "14"
  col4_pin: "14"                    # was "13"
  keypad_keys: "1234567890*#ABCD"   # was "123A456B789C*0#D"
```

All the pins, with those two changes, are:

| Substitution | Pin | Test point |
|---|---|---|
| `row1_pin` | `4` | `TP13` |
| `row2_pin` | `32` | `TP12` |
| `row3_pin` | `33` | `TP11` |
| `row4_pin` | `25` | `TP10` |
| `col1_pin` | `26` | `TP6` |
| `col2_pin` | `27` | `TP7` |
| `col3_pin` | `13` | `TP8` |
| `col4_pin` | `14` | `TP9` |

Do not add `has_diodes`: the diodes are gone.

If you did not fit the optional NFC board, expect NFC warnings in the log.

#### 7. Test every button

Turn your door automation **off** first: the two bars send a close request with no code.

To see single key presses, turn on **Debug mode** (see [Debug mode](#debug-mode)) and watch the ESPHome log. Turn it off afterwards, because the log then shows every digit of any code typed.

| Button | Pad | Expected key |
|---|---|---|
| Digits, top three rows | `S1`-`S9` | `1`-`9` |
| Bottom row: left, middle, right | `S11`, `S10`, `S12` | `*`, `0`, `#` |
| Bottom bar | `S13` | `A` (close request) |
| Top bar | `S14` | `B` (close request) |

Then test in Home Assistant under **Developer tools > Events**:

| Listen for | Do this | Expected |
|---|---|---|
| `esphome.keypad_code` | Type `1234#` | `code: "1234"` |
| `esphome.keypad_code` | Type `12*34#` | `code: "34"` |
| `esphome.keypad_close` | Press either bar | One event |

#### 8. Troubleshooting

| Symptom | Likely cause |
|---|---|
| One button does nothing | Dirty pad or rubber contact, or a broken trace between the pad and your solder point |
| A whole row or column is dead | That wire's joint, or the wrong ESP32 pin |
| Buttons give the wrong digits | Two wires swapped, or the `keys` line not updated |
| Keys appear without being pressed | Solder or a scraped spot bridging to a neighbouring trace |
| Nothing works | Power, or a diode or `U1` not fully removed |

Two buttons held together are ignored by the firmware. That is expected.

## Battery and sleep

The keypad sleeps whenever nothing is happening, so a small battery lasts longer. How it works:

| | |
|---|---|
| Wakes when | A key is pressed. It cannot be woken over Wi-Fi. |
| Stays awake | 10 seconds after the last key press or after it connects to Home Assistant, whichever is later. Change this with the `awake_time` substitution. It stays awake longer while another client is connected, and for `service_time` (5 minutes) after power-on or a reset. |
| Never sleeps during | An update over Wi-Fi, a write to the NFC chip, or while a key is held down |
| Turn sleep off | Set the `sleep_enabled` substitution to `"false"` |

**The key that wakes it.** Waking restarts the chip, so the keypad reads the matrix again right after it starts to find out which key it was. If your finger has already lifted, the key cannot be read and the first digit of the code is missing. The code is then wrong, and counts as a failed attempt towards the lockout. Press the first key firmly and let it go after a moment. With **Debug mode** on, the log says whether the wake key was read.

**What lasts on a battery.** The chip itself sleeps at a few microseconds' worth of power, but the rest of the board does not:

- Most ESP32 development boards keep a USB-serial chip, a regulator and a power LED running all the time. That is typically several milliamps, which flattens a 450 mAh battery in days however well the chip sleeps. The figures here are typical ones, not measured on your board.
- Each wake costs most while it reconnects to Wi-Fi. A static IP and `fast_connect` shorten it (see [Installation](#installation)).
- Measure the idle current of your build with a meter in line with the battery. Under about 100 µA is a good result. If you see milliamps, the board or the power circuit is the cause, not the firmware.
- A charger or boost board such as the PowerBoost in the [Chamberlain conversion](#5-power) also draws current while idle. Check its figure in its data sheet.

## Installation

Do these in order.

### 1. Build and flash the keypad

The firmware lives in this repository, at the same version as the integration: [`esphome/garage-keypad.yaml`](esphome/garage-keypad.yaml). It sets up the keypad, the NFC tag and the events, and fetches its `gk_nfc_tag` component from this repository at the matching release tag. If you did not fit the optional NFC board, the log shows NFC warnings and phone taps are unavailable; codes still work.

1. In the ESPHome dashboard, create a new device and copy in the contents of `esphome/garage-keypad.yaml`.
2. Add the connection settings the file does not include: `wifi`, `api` (with an encryption key) and `ota`. [`esphome/secrets.example.yaml`](esphome/secrets.example.yaml) lists suitable secrets. A sleeping keypad reconnects every time it wakes, so these settings make that faster and stop it rebooting when Wi-Fi is briefly away:

   ```yaml
   wifi:
     ssid: !secret wifi_ssid
     password: !secret wifi_password
     fast_connect: true
     reboot_timeout: 0s
     manual_ip:            # a fixed address skips the DHCP wait
       static_ip: 192.168.1.50
       gateway: 192.168.1.1
       subnet: 255.255.255.0

   api:
     reboot_timeout: 0s
     encryption:
       key: !secret api_encryption_key

   ota:
     - platform: esphome
   ```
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

The entry adds four entities to the keypad's own ESPHome device, next to its **Status** and **WiFi Signal**: **Access** (an event), **Last authorized** (a sensor), **Phone tap** (a switch) and **Debug mode** (a switch). They take the device's name and area, so a keypad called `Garage Door Keypad` in the Garage shows them as `Garage Door Keypad Access` and so on. Before 0.4.6 they were on a separate **Garage Keypad** device. That device is removed when the integration loads. To remove any other leftover device from an earlier version, open it and choose **Delete**. The live keypad device cannot be deleted this way.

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

## Testing that the keypad works

Work through these in order. Each step proves one more link in the chain, so the first one that fails tells you where to look. Do them next to the keypad, with Home Assistant open on your phone or laptop.

### Before you start

- Create a **throwaway test code** for yourself in the card, such as `246810`. Do not use a real code, because step 2 shows typed codes in plain text.
- If you have an automation that opens the door, **disable it** for the test, so a successful code does not open the garage.
- The keypad sleeps. **Press `*` to wake it** and give it a few seconds to connect before each step. It stays awake for about 10 seconds, so for the steps that take longer, press `*` again.

### 1. The device is online

1. Open the keypad's ESPHome device page. **Status** should be `Connected` and **WiFi Signal** should have a value.
2. In the ESPHome log, you should have seen `Writing tag content` then `Tag content verified` after the last flash.

### 2. Keys reach Home Assistant

1. Go to **Developer tools → Events**. Under **Listen to events**, enter `esphome.keypad_code` and press **Start listening**.
2. At the keypad, type `1234` then `#`.
3. An event should appear with `code: "1234"` and the keypad's `device_id`.

If nothing appears, no digit is reaching Home Assistant. Check that **Allow the device to perform Home Assistant actions** is on, and read [Troubleshooting](#troubleshooting). If some keys type the wrong digit or nothing, recheck the row and column wiring.

Also confirm the other keys behave:

| Type | Expected |
|---|---|
| `12*34#` | The `*` clears, and the event carries `34`. |
| `12A3#` | The letter is ignored, and the event carries `123`. |
| `123` then wait 10 seconds | Nothing is sent. |

### 3. A correct code is granted

1. Under **Listen to events**, enter `garage_keypad_attempt` and press **Start listening**.
2. Type your test code and `#`.
3. An event should arrive with `result: granted`, `methods: [code]` and your name.
4. On the keypad's device, **Last authorized** now shows your name, and the **Access** event entity shows `granted`.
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

Do this last, because it blocks the keypad for 30 seconds.

1. Type a wrong code 5 times within 5 minutes.
2. The fifth gives `result: locked_out` with `reason: too_many_failures`.
3. Type your **correct** code. It is still refused (`locked_out`, reason `locked_out`).
4. Wait 30 seconds, or reload the integration (the entry's three-dot menu, **Reload**), then confirm your correct code works again.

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

## Entities and events

### Entities (created by this integration)

All four are on the keypad's ESPHome device, so their names start with the device's name, and with its area if Home Assistant shows one.

| Entity | What it shows |
|---|---|
| **Access** (event) | One event per decision, of type `granted`, `denied`, `locked_out`, `awaiting_second` or `close` |
| **Last authorized** (sensor) | The name of the last Person let in. Attributes: `person_entity_id`, `methods`, `used_at`. Kept across restarts. |
| **Phone tap** (switch) | On: phones can authorize people. Off: phone scans are denied. Only admins can change it by hand. Automations can change it freely. |
| **Debug mode** (switch) | On: the keypad logs each key press to the ESPHome log. See [Debug mode](#debug-mode). Only admins can change it by hand. |

### Debug mode

Turn on **Debug mode** to see what the keypad is doing in the ESPHome log (the device page in the ESPHome dashboard, or `esphome logs`).

- Each key press is logged, for example `Key pressed: 5`. The digits of a code are logged as typed.
- Each wake is explained: whether a key woke it, which key it read, and how long it took to connect.
- The switch lives in Home Assistant, so you can change it while the keypad sleeps. The keypad picks it up the next time it wakes and connects, and keeps the setting.
- The keypad still sleeps in debug mode. Open the log over USB (which resets the board and keeps it awake for 5 minutes), or press a key and connect the log right away: it stays awake while the log is connected. See [Updating and watching the log](#updating-and-watching-the-log).

Leave it off when you are not testing: anyone who can read the log can read the codes.

Even with Debug mode off, the log always says which setting the keypad is using, so you can tell why key presses are not shown:

- `Debug mode is off (saved setting)` is logged at every start, using the copy kept in flash.
- `Debug mode is on (from Home Assistant)` is logged once Home Assistant has sent the setting.
- If Home Assistant itself has not connected 8 seconds after the first client, a warning says so (a log viewer on its own does not count). Check that the keypad is online in Home Assistant.
- If Home Assistant is connected but does not answer within 5 seconds, or the call fails, a warning says so and the keypad keeps using the saved setting. Check that **Allow the device to perform Home Assistant actions** is on, and that the integration is 0.4.6 or later and set up.

The keypad reads the setting by calling the `garage_keypad.get_settings` action each time it connects to Home Assistant. It never refers to the switch's entity ID, so you can rename the switch or use **Recreate entity IDs** at any time without flashing the keypad. This needs firmware and integration 0.4.6 or later; older firmware reads the switch by its entity ID.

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
- **There is a lockout.** 5 wrong codes within 5 minutes block the keypad for 30 seconds, for everyone. It also means someone can lock your family out by guessing at the keypad.
- **Phone taps rely on the user's Home Assistant login.** The tag URL is public, which is fine because only a scan from a signed-in user's phone app counts, and only if the keypad also saw a phone.
- **Debug mode logs the digits you type.** Anyone who can read the ESPHome log can read them. Only administrators can switch it on by hand, and it should be off in normal use.
- Only administrators can switch **Phone tap** off by hand, because turning it off lets "phone and code" people in with a code alone.
- Keep Wi-Fi and API secrets in `secrets.yaml`, out of any file you publish.

## Troubleshooting

| Symptom | Check |
|---|---|
| Garage Keypad is not in the Add integration list | If an entry already exists, it is hidden on purpose (one entry only). Look for it under **Devices & services**. Otherwise check that HACS downloaded it into `custom_components/garage_keypad`, that you restarted, and the Home Assistant log for `garage_keypad`. |
| No keypad in the device list | The keypad must be adopted in the ESPHome integration first, and online. |
| The keypad is "unavailable" or "disconnected" in Home Assistant | It is asleep. That is normal between uses. Press a key to wake it. |
| The first code after a pause is wrong, later ones work | The key that woke it was released before it could be read, so the first digit was lost. Press the first key firmly, and turn on **Debug mode** to see whether the wake key was read. |
| Key presses are not shown in the log with Debug mode on | Read the first lines after a wake. `Debug mode is off (saved setting)` followed by a warning that Home Assistant has not connected, or that it sent no setting, means the keypad cannot get the setting: check that **Allow the device to perform Home Assistant actions** is on, and that the integration is 0.4.6 or later and set up (restart Home Assistant after updating). |
| Cannot connect the ESPHome log or an update | The keypad is asleep and cannot be woken over Wi-Fi. Over USB, opening the port resets the board and it then stays awake for 5 minutes. If your board does not reset, or you use Wi-Fi, press a key and connect right away: it stays awake while you are connected. See [Updating and watching the log](#updating-and-watching-the-log). |
| The battery goes flat in days | The board draws current even when the chip sleeps. See [Battery and sleep](#battery-and-sleep). |
| Typing a code does nothing | Is **Allow the device to perform Home Assistant actions** on? Then listen to `esphome.keypad_code` in Developer tools → Events and type a code. If no event appears, the problem is on the ESPHome side. |
| The event appears but the result is `denied` / `unknown_code` | The code must belong to a Person (set it in the card), and the keypad must be the device chosen in the integration entry. Events from other ESPHome devices are ignored. |
| Every code is refused | You may be locked out. Wait 30 seconds or reload the integration. |
| Phone tap gives `no_person` | The scanning user must be linked to a Person. |
| Phone tap gives `phone_not_at_keypad` | The app reported the scan but the keypad did not see a phone within 30 seconds. Check `esphome.keypad_nfc_tap` fires when you tap. |
| Phone tap gives `phone_disabled` | The **Phone tap** switch is off. |
| Nothing happens on a phone tap | The scan only counts if it comes from the Home Assistant app on that user's phone. Check NFC is on and the app is signed in. |
| Phone doesn't react to the tag | Hold the phone's NFC area against the antenna, and look for `Writing tag content` or errors in the ESPHome log. Make sure the antenna isn't on or behind metal. |
| `esphome.keypad_nfc_tap` never fires | Check the I2C wiring (SDA GPIO21, SCL GPIO22) and the log for I2C errors. The ST25DV answers at address `0x53`. |
| The card is not in the card list | Hard-refresh the browser and confirm the integration has been added. |
| A leftover device can't be deleted | Update to 0.2.2 or newer. The live keypad device itself cannot be deleted; remove the integration entry instead. |

## Limitations

- The NFC tag image is written for the 4 Kbit ST25DV only.
- Battery reporting is not implemented.
- The key that wakes the keypad is lost if it is released very quickly, which makes the first code wrong.
- A sleeping keypad cannot be reached over Wi-Fi until a key is pressed.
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
esphome/                           the keypad firmware (device YAML, gk_nfc_tag and gk_sleep)
scripts/                           check_versions.py and bump_version.py
tests/                             unit tests
docs/                              images and the history schema
hacs.json                          HACS metadata
.github/workflows/                 hassfest, tests, version check, release
```
