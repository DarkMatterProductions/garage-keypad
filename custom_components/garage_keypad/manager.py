"""Decides who is authorized from keypad codes and phone scans."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import secrets
import time

from homeassistant.core import Event, HomeAssistant, State, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_removed_domain,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CHANGE_WINDOW,
    DOMAIN,
    EVENT_ACCESS_GRANTED,
    EVENT_ATTEMPT,
    EVENT_CLOSE,
    FAILURE_WINDOW,
    HISTORY_LIMIT,
    LOCKOUT_TIME,
    MAX_CHANGES,
    MAX_CODE_LENGTH,
    MAX_FAILURES,
    METHOD_CODE,
    METHOD_KEYPAD,
    METHOD_PHONE,
    MIN_CODE_LENGTH,
    REPEAT_COOLDOWN,
    RESULT_AWAITING,
    RESULT_CLOSE,
    RESULT_DENIED,
    RESULT_GRANTED,
    RESULT_LOCKED_OUT,
    RULE_BOTH,
    RULE_EITHER,
    SECOND_STEP_WINDOW,
    SIGNAL_ACCESS,
    SIGNAL_SETTINGS,
    TAP_WAIT,
    TAP_WINDOW,
)


class CodeError(Exception):
    """A code could not be saved."""

    def __init__(self, key: str, message: str) -> None:
        super().__init__(message)
        self.key = key


def valid_format(code: str) -> bool:
    """Return True if the code is an acceptable string of ASCII digits."""
    return (
        MIN_CODE_LENGTH <= len(code) <= MAX_CODE_LENGTH
        and code.isascii()
        and code.isdigit()
    )


class KeypadManager:
    """Own the code store and the lockout state."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._store: Store[dict] = Store(
            hass, 1, f"{DOMAIN}.codes", private=True, atomic_writes=True
        )
        self._salt = ""
        self._codes: dict[str, str] = {}  # person id -> hash
        self._failures: list[float] = []
        self._locked_until = 0.0
        self._changes: dict[str, list[float]] = {}
        self._lock = asyncio.Lock()
        self._rules: dict[str, str] = {}  # person id -> rule, if not "either"
        self._tag_ids: set[str] = set()  # tag IDs the keypad has reported
        self.phone_enabled = True  # global: may phones authorize anyone?
        self.debug_enabled = False  # global: does the keypad log key presses?
        self._taps: dict[str, dict] = {}  # tag id -> latest detection
        self._pending: dict[str, tuple[str, object]] = {}  # person -> (method, cancel)
        self._last_phone: dict[str, float] = {}
        self._history_store: Store[list] = Store(
            hass, 1, f"{DOMAIN}.history", private=True, atomic_writes=True
        )
        self.history: list[dict] = []

    async def async_load(self) -> None:
        data = await self._store.async_load()
        if data is None:
            data = {"salt": secrets.token_hex(16), "codes": {}}
            await self._store.async_save(data)
        self._salt = data["salt"]
        self._codes = data["codes"]
        self._rules = data.get("rules", {})
        self._tag_ids = set(data.get("tag_ids", []))
        self.phone_enabled = bool(data.get("phone_enabled", True))
        self.debug_enabled = bool(data.get("debug_enabled", False))
        self.history = await self._history_store.async_load() or []
        # Drop codes of people deleted while the integration wasn't loaded
        registry = er.async_get(self.hass)
        current = self.people()
        stale = [
            person_id
            for person_id in {*self._codes, *self._rules}
            if person_id not in current
            and registry.async_get_entity_id("person", "person", person_id) is None
        ]
        for person_id in stale:
            self._codes.pop(person_id, None)
            self._rules.pop(person_id, None)
        if stale:
            await self._async_save()

    @callback
    def async_track_removals(self):
        """Delete a person's code when the person is deleted."""

        async def _removed(event: Event) -> None:
            old: State | None = event.data.get("old_state")
            if old is None or (person_id := old.attributes.get("id")) is None:
                return
            # A renamed entity keeps its registry entry; a deleted one doesn't
            registry = er.async_get(self.hass)
            if registry.async_get_entity_id("person", "person", person_id):
                return
            async with self._lock:
                self._cancel_pending(person_id)
                code = self._codes.pop(person_id, None)
                rule = self._rules.pop(person_id, None)
                if code is not None or rule is not None:
                    await self._async_save()

        return async_track_state_removed_domain(self.hass, "person", _removed)

    async def _async_save(self) -> None:
        await self._store.async_save(
            {
                "salt": self._salt,
                "codes": self._codes,
                "rules": self._rules,
                "tag_ids": sorted(self._tag_ids),
                "phone_enabled": self.phone_enabled,
                "debug_enabled": self.debug_enabled,
            }
        )

    async def async_close(self) -> None:
        """Cancel timers and flush history before unloading."""
        for person_id in list(self._pending):
            self._cancel_pending(person_id)
        await self._history_store.async_save(self.history)

    async def _async_hash(self, code: str) -> str:
        def _hash() -> str:
            return hashlib.scrypt(
                code.encode(), salt=bytes.fromhex(self._salt), n=2**14, r=8, p=1
            ).hex()

        return await self.hass.async_add_executor_job(_hash)

    @callback
    def people(self) -> dict[str, State]:
        """Return person states keyed by person id."""
        return {
            state.attributes["id"]: state
            for state in self.hass.states.async_all("person")
            if "id" in state.attributes
        }

    def has_code(self, person_id: str) -> bool:
        return person_id in self._codes

    def rule(self, person_id: str) -> str:
        return self._rules.get(person_id, RULE_EITHER)

    async def async_set_rule(self, person_id: str, rule: str) -> None:
        async with self._lock:
            if (person := self.people().get(person_id)) is None:
                raise CodeError("not_found", "That person no longer exists.")
            if rule == RULE_BOTH and not person.attributes.get("user_id"):
                raise CodeError(
                    "no_login", "Link a login to this person to require a phone."
                )
            if rule == RULE_EITHER:
                self._rules.pop(person_id, None)
            else:
                self._rules[person_id] = rule
            self._cancel_pending(person_id)
            await self._async_save()

    async def async_set_phone_enabled(self, enabled: bool) -> None:
        """Turn phone taps on or off for everyone."""
        async with self._lock:
            if enabled == self.phone_enabled:
                return
            self.phone_enabled = enabled
            # A half-finished "phone and code" attempt can't be completed
            # under the other setting, so start over rather than guess.
            for person_id in list(self._pending):
                self._cancel_pending(person_id)
            await self._async_save()
        async_dispatcher_send(self.hass, SIGNAL_SETTINGS)

    async def async_set_debug_enabled(self, enabled: bool) -> None:
        """Turn key press logging on the keypad on or off.

        The keypad reads this switch from Home Assistant each time it wakes.
        """
        async with self._lock:
            if enabled == self.debug_enabled:
                return
            self.debug_enabled = enabled
            await self._async_save()
        async_dispatcher_send(self.hass, SIGNAL_SETTINGS)

    async def async_set_code(
        self, person_id: str, code: str, user_id: str, is_admin: bool
    ) -> None:
        if not valid_format(code):
            raise CodeError(
                "invalid_code",
                f"Use {MIN_CODE_LENGTH} to {MAX_CODE_LENGTH} digits.",
            )
        async with self._lock:
            if person_id not in self.people():
                raise CodeError("not_found", "That person no longer exists.")
            if not is_admin:
                now = time.monotonic()
                recent = [
                    t for t in self._changes.get(user_id, []) if now - t < CHANGE_WINDOW
                ]
                if len(recent) >= MAX_CHANGES:
                    raise CodeError("rate_limited", "Too many changes. Try later.")
                self._changes[user_id] = [*recent, now]
            digest = await self._async_hash(code)
            if any(
                other != person_id and hmac.compare_digest(saved, digest)
                for other, saved in self._codes.items()
            ):
                raise CodeError("unavailable", "Choose a different code.")
            self._codes[person_id] = digest
            await self._async_save()

    async def async_clear_code(self, person_id: str) -> None:
        async with self._lock:
            self._cancel_pending(person_id)
            if self._codes.pop(person_id, None) is not None:
                await self._async_save()

    # Keypad codes

    async def async_handle_code(self, code: str) -> None:
        """Check a code typed at the keypad. Attempts are processed one at a time."""
        async with self._lock:
            now = time.monotonic()
            if now < self._locked_until:
                self._record(RESULT_LOCKED_OUT, [METHOD_CODE], reason="locked_out")
                return

            person = None
            if valid_format(code):
                digest = await self._async_hash(code)
                people = self.people()
                for person_id, saved in self._codes.items():
                    if hmac.compare_digest(saved, digest):
                        person = people.get(person_id)
                        break

            if person is not None:
                if not await self._async_login_active(person):
                    self._record(
                        RESULT_DENIED, [METHOD_CODE], person, "login_inactive"
                    )
                else:
                    if self._apply_rule(person, METHOD_CODE):
                        self._failures.clear()
                    return

            self._failures = [t for t in self._failures if now - t < FAILURE_WINDOW]
            self._failures.append(now)
            locked = len(self._failures) >= MAX_FAILURES
            if locked:
                self._failures.clear()
                self._locked_until = now + LOCKOUT_TIME
                self._record(
                    RESULT_LOCKED_OUT, [METHOD_CODE], reason="too_many_failures"
                )
            elif person is None:
                self._record(RESULT_DENIED, [METHOD_CODE], reason="unknown_code")

    # Close request

    @callback
    def handle_close(self) -> None:
        """A close key (A-D) was pressed at the keypad.

        Closing needs no code, so it works during a lockout and does not count
        as a failure. It is recorded in the history like any other keypad event.
        """
        self._record(RESULT_CLOSE, [METHOD_KEYPAD])

    # Phone taps

    async def async_handle_tap(self, tag_id: str) -> None:
        """The keypad detected a phone at its tag."""
        if not tag_id:
            return
        self._taps[tag_id] = {"time": time.monotonic(), "used_by": None}
        if tag_id not in self._tag_ids:
            async with self._lock:
                self._tag_ids.add(tag_id)
                await self._async_save()

    def _fresh_tap(self, tag_id: str) -> dict | None:
        tap = self._taps.get(tag_id)
        if tap is None or time.monotonic() - tap["time"] > TAP_WINDOW:
            return None
        return tap

    async def async_handle_scan(
        self, tag_id: str, device_id: str | None, user_id: str | None
    ) -> None:
        """A tag was scanned. Only scans from a signed-in phone app count."""
        if not user_id or not self._is_users_phone(device_id, user_id):
            return
        # The app's message can overtake the keypad's, so wait briefly
        for _ in range(int(TAP_WAIT / 0.1)):
            if self._fresh_tap(tag_id):
                break
            await asyncio.sleep(0.1)

        async with self._lock:
            tap = self._fresh_tap(tag_id)
            if tap is None and tag_id not in self._tag_ids:
                return  # some other tag in the house
            person = next(
                (
                    state
                    for state in self.people().values()
                    if state.attributes.get("user_id") == user_id
                ),
                None,
            )
            if person is None:
                self._record(RESULT_DENIED, [METHOD_PHONE], reason="no_person")
                return
            if not self.phone_enabled:
                person_id = person.attributes["id"]
                now = time.monotonic()
                last = self._last_phone.get(person_id)
                if last is None or now - last >= REPEAT_COOLDOWN:
                    self._last_phone[person_id] = now
                    self._record(
                        RESULT_DENIED, [METHOD_PHONE], person, "phone_disabled"
                    )
                return
            if tap is None:
                self._record(
                    RESULT_DENIED, [METHOD_PHONE], person, "phone_not_at_keypad"
                )
                return
            if not await self._async_login_active(person):
                self._record(RESULT_DENIED, [METHOD_PHONE], person, "login_inactive")
                return

            person_id = person.attributes["id"]
            now = time.monotonic()
            last = self._last_phone.get(person_id)
            if last is not None and now - last < REPEAT_COOLDOWN:
                return
            # One person per detection
            if tap["used_by"] is not None:
                if tap["used_by"] != person_id:
                    self._record(
                        RESULT_DENIED, [METHOD_PHONE], person, "tap_already_used"
                    )
                return
            tap["used_by"] = person_id
            self._last_phone[person_id] = now
            self._apply_rule(person, METHOD_PHONE)

    def _is_users_phone(self, device_id: str | None, user_id: str) -> bool:
        """True if the device is a mobile app registered to this login."""
        if not device_id:
            return False
        device = dr.async_get(self.hass).async_get(device_id)
        if device is None:
            return False
        # Newer HA gives a device one config entry; older versions give a set
        if hasattr(device, "config_entry_id"):
            entry_ids = [device.config_entry_id]
        else:
            entry_ids = list(device.config_entries)
        for entry_id in entry_ids:
            entry = self.hass.config_entries.async_get_entry(entry_id or "")
            if (
                entry is not None
                and entry.domain == "mobile_app"
                and entry.data.get("user_id") == user_id
            ):
                return True
        return False

    # Rules and results

    def _apply_rule(self, person: State, method: str) -> bool:
        """Grant, or wait for the second step. Returns True if granted."""
        person_id = person.attributes["id"]
        # With phones off, a code alone is enough for "phone and code" people
        if self.rule(person_id) != RULE_BOTH or not self.phone_enabled:
            self._record(RESULT_GRANTED, [method], person)
            return True

        first = self._pending.get(person_id)
        self._cancel_pending(person_id)
        if first is not None and first[0] != method:
            self._record(RESULT_GRANTED, [first[0], method], person)
            return True

        @callback
        def _expired(_now) -> None:
            if self._pending.pop(person_id, None) is not None:
                self._record(
                    RESULT_DENIED, [method], person, "second_step_timeout"
                )

        self._pending[person_id] = (
            method,
            async_call_later(self.hass, SECOND_STEP_WINDOW, _expired),
        )
        self._record(RESULT_AWAITING, [method], person)
        return False

    @callback
    def _cancel_pending(self, person_id: str) -> None:
        if (pending := self._pending.pop(person_id, None)) is not None:
            pending[1]()

    async def _async_login_active(self, person: State) -> bool:
        """Reject people whose linked login has been deactivated or removed."""
        if (user_id := person.attributes.get("user_id")) is None:
            return True
        user = await self.hass.auth.async_get_user(user_id)
        return user is not None and user.is_active

    @callback
    def _record(
        self,
        result: str,
        methods: list[str],
        person: State | None = None,
        reason: str | None = None,
    ) -> None:
        """Add to history and tell entities and automations."""
        info = {
            "time": dt_util.now().isoformat(timespec="seconds"),
            "result": result,
            "methods": methods,
            "reason": reason,
            "person_id": person.attributes["id"] if person else None,
            "person_entity_id": person.entity_id if person else None,
            "name": person.name if person else None,
            "user_id": person.attributes.get("user_id") if person else None,
        }
        self.history.append(info)
        del self.history[:-HISTORY_LIMIT]
        self._history_store.async_delay_save(lambda: self.history, 1)
        async_dispatcher_send(self.hass, SIGNAL_ACCESS, result, dict(info))
        self.hass.bus.async_fire(EVENT_ATTEMPT, dict(info))
        if result == RESULT_GRANTED:
            self.hass.bus.async_fire(EVENT_ACCESS_GRANTED, dict(info))
        elif result == RESULT_CLOSE:
            self.hass.bus.async_fire(EVENT_CLOSE, dict(info))
