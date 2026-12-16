"""Set the integration (manifest and const) and firmware to the same new version.

Usage: python scripts/bump_version.py 0.2.0
"""

import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from check_versions import CONST, CONST_RE, FIRMWARE, FIRMWARE_RE, MANIFEST  # noqa: E402

VERSION_RE = re.compile(r"\d+\.\d+\.\d+")
MANIFEST_RE = re.compile(r'("version":\s*")[^"]+(")')


def main() -> int:
    if len(sys.argv) != 2 or not VERSION_RE.fullmatch(sys.argv[1]):
        print("Usage: python scripts/bump_version.py MAJOR.MINOR.PATCH")
        return 2
    new = sys.argv[1]
    MANIFEST.write_text(
        MANIFEST_RE.sub(rf"\g<1>{new}\g<2>", MANIFEST.read_text(encoding="utf-8")),
        encoding="utf-8",
    )
    CONST.write_text(
        CONST_RE.sub(rf'\g<1>"{new}"', CONST.read_text(encoding="utf-8")),
        encoding="utf-8",
    )
    FIRMWARE.write_text(
        FIRMWARE_RE.sub(rf'\g<1>"{new}"', FIRMWARE.read_text(encoding="utf-8")),
        encoding="utf-8",
    )
    print(f"Set integration and firmware to {new}. Commit, then tag v{new}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
