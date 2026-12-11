"""Firmware/integration version matching. No Home Assistant imports, so it can be unit tested."""

from __future__ import annotations

import re

# The firmware declares `esphome: project: name: garage_keypad.firmware`. ESPHome turns the
# part before the dot into the device's manufacturer and shows the project version in
# the device's software version, as "<version> (ESPHome <esphome version>)".
FIRMWARE_MANUFACTURER = "garage_keypad"

OK = "ok"
MISMATCH = "mismatch"
UNKNOWN = "unknown"

_LEADING_VERSION = re.compile(r"\s*v?(\S+?)(?:\s|$)")
_HAS_ESPHOME_SUFFIX = re.compile(r"\(ESPHome [^)]*\)\s*$")


def parse_firmware_version(manufacturer: str | None, sw_version: str | None) -> str | None:
    """The firmware's own version, or None if the device isn't running this project.

    A device without an ESPHome project reports only ESPHome's version, which must not
    be mistaken for ours. The manufacturer decides when it is known; the "(ESPHome ...)"
    suffix is only trusted when the manufacturer is missing.
    """
    if not sw_version:
        return None
    if manufacturer is not None:
        if manufacturer != FIRMWARE_MANUFACTURER:
            return None
    elif not _HAS_ESPHOME_SUFFIX.search(sw_version):
        return None
    match = _LEADING_VERSION.match(sw_version)
    return match.group(1) if match else None


def firmware_status(
    manufacturer: str | None, sw_version: str | None, integration_version: str
) -> tuple[str, str | None]:
    """Compare the firmware's version with the integration's. Returns (status, firmware)."""
    firmware = parse_firmware_version(manufacturer, sw_version)
    if firmware is None:
        return UNKNOWN, None
    return (OK if firmware == integration_version else MISMATCH), firmware
