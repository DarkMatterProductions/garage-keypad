"""Copy the blueprints that ship with the integration into the user's config folder.

Home Assistant only lists blueprints found under <config>/blueprints, and HACS only
installs custom_components/<domain>, so the integration puts them there itself.
"""

from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path

_LOGGER = logging.getLogger(__name__)


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sync_blueprints(source: Path, target: Path, installed: dict[str, str]) -> dict[str, str]:
    """Copy every blueprint under `source` to the same relative path under `target`.

    `installed` maps each relative path to the hash of the copy this function last
    wrote. A file is only replaced when it is missing, or when it still matches what
    was last written (so the user never changed it). A file the user edited, or
    imported themselves, is left alone. Returns the updated `installed` mapping.
    """
    record = dict(installed)
    for src in sorted(source.rglob("*.yaml")):
        rel = src.relative_to(source).as_posix()
        data = src.read_bytes()
        wanted = _digest(data)
        dest = target / rel
        if dest.exists():
            current = _digest(dest.read_bytes())
            if current == wanted:
                record[rel] = wanted
                continue
            if installed.get(rel) != current:
                _LOGGER.info("Leaving %s alone because it was changed or imported by hand", dest)
                continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        temp = dest.with_name(dest.name + ".tmp")
        temp.write_bytes(data)
        os.replace(temp, dest)
        record[rel] = wanted
        _LOGGER.debug("Installed blueprint %s", dest)
    return record
