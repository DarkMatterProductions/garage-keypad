"""Access-decision logic. No Home Assistant imports, so it can be unit tested."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import re
from typing import Any

UNKNOWN = "Unknown"
ENTERED = "entered"
ACCEPTED = "accepted"
REJECTED = "rejected"

_PIN_RE = re.compile(r"\d{4,8}")
_ITERATIONS = 10_000


def valid_pin(pin: str) -> bool:
    """A PIN is 4 to 8 digits, which is what the keypad firmware can send."""
    return bool(_PIN_RE.fullmatch(pin))


def hash_pin(salt: str, pin: str) -> str:
    """Hash a PIN so the plain code is never stored."""
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), _ITERATIONS).hex()


def find_person_by_pin(salt: str, people: list[dict[str, Any]], pin: str) -> str | None:
    """Return the person entity whose PIN matches, or None."""
    if not valid_pin(pin):
        return None
    candidate = hash_pin(salt, pin)
    found: str | None = None
    for person in people:  # no early exit, so timing doesn't reveal which matched
        stored = person.get("pin_hash")
        if stored and hmac.compare_digest(stored, candidate):
            found = person["person"]
    return found


@dataclass
class Channel:
    """Outcome of the latest attempt on one input (keypad or phone tap)."""

    result: str | None = None
    person: str | None = None
    failures: int = 0

    def begin(self) -> None:
        """A code was entered and is being checked."""
        self.result = ENTERED

    def finish(self, accepted: bool, person: str) -> None:
        self.result = ACCEPTED if accepted else REJECTED
        self.person = person or UNKNOWN
        self.failures = 0 if accepted else self.failures + 1

    def as_dict(self) -> dict[str, Any]:
        return {"result": self.result, "person": self.person, "failures": self.failures}

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> Channel:
        data = data or {}
        return cls(data.get("result"), data.get("person"), int(data.get("failures", 0)))
