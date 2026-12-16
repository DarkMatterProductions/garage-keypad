"""Fail unless the integration, the firmware and (optionally) a git tag share one version.

Usage: python scripts/check_versions.py [TAG]
"""

import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "custom_components" / "garage_keypad" / "manifest.json"
CONST = ROOT / "custom_components" / "garage_keypad" / "const.py"
FIRMWARE = ROOT / "esphome" / "garage-keypad.yaml"
CONST_RE = re.compile(r'^(VERSION\s*=\s*)"([^"]+)"', re.MULTILINE)
FIRMWARE_RE = re.compile(r'^(\s*firmware_version:\s*)"?([^"\s#]+)"?', re.MULTILINE)


def main() -> int:
    versions = {
        "integration (manifest.json)": json.loads(MANIFEST.read_text(encoding="utf-8"))["version"],
    }
    match = CONST_RE.search(CONST.read_text(encoding="utf-8"))
    versions["integration (const.py)"] = match.group(2) if match else "<not found>"
    match = FIRMWARE_RE.search(FIRMWARE.read_text(encoding="utf-8"))
    versions["firmware (garage-keypad.yaml)"] = match.group(2) if match else "<not found>"
    if len(sys.argv) > 1:
        versions["git tag"] = sys.argv[1].removeprefix("v")

    for where, version in versions.items():
        print(f"{where}: {version}")
    if len(set(versions.values())) != 1:
        print("ERROR: versions differ. Use scripts/bump_version.py to change them together.")
        return 1
    print("OK: all versions match")
    return 0


if __name__ == "__main__":
    sys.exit(main())
