import asyncio
import importlib.util
import pathlib
import sys
import types
import unittest
from unittest.mock import MagicMock, patch

# manager.py imports Home Assistant, which isn't needed to test the access logic,
# so stub those modules and load the package without running its __init__.
_PKG_DIR = pathlib.Path(__file__).parents[1] / "custom_components" / "garage_keypad"


def _load():
    for name in (
        "homeassistant",
        "homeassistant.core",
        "homeassistant.helpers",
        "homeassistant.helpers.dispatcher",
        "homeassistant.helpers.event",
        "homeassistant.helpers.storage",
        "homeassistant.util",
    ):
        sys.modules[name] = MagicMock()
    sys.modules["homeassistant.core"].callback = lambda func: func
    for name in ("homeassistant.helpers", "homeassistant.util"):
        sys.modules[name].device_registry = MagicMock()
        sys.modules[name].entity_registry = MagicMock()
        sys.modules[name].dt = MagicMock()
    sys.modules["homeassistant.util"].dt.now.return_value.isoformat.return_value = "t"

    package = types.ModuleType("garage_keypad")
    package.__path__ = [str(_PKG_DIR)]
    sys.modules["garage_keypad"] = package
    modules = {}
    for name in ("const", "manager"):
        spec = importlib.util.spec_from_file_location(
            f"garage_keypad.{name}", _PKG_DIR / f"{name}.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        modules[name] = module
    return modules["const"], modules["manager"]


const, manager = _load()


def person(person_id, name, user_id=None):
    state = MagicMock()
    state.entity_id = f"person.{name}"
    state.name = name
    state.attributes = {"id": person_id, "user_id": user_id}
    return state


class FormatTests(unittest.TestCase):
    def test_valid(self):
        for good in ("123456", "12345678", "000000"):
            self.assertTrue(manager.valid_format(good), good)

    def test_invalid(self):
        for bad in ("", "1234", "12345", "123456789", "12345a", "123 456", "123456\n", "١٢٣٤٥٦"):
            self.assertFalse(manager.valid_format(bad), bad)


class ManagerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.hass = MagicMock()
        self.mgr = manager.KeypadManager(self.hass)
        self.mgr._salt = "00" * 16
        self.alice = person("a", "alice")
        self.mgr.people = lambda: {"a": self.alice}

        async def fake_hash(code):
            return f"hash:{code}"

        self.mgr._async_hash = fake_hash

        async def save():
            pass

        self.mgr._async_save = save
        patcher = patch.object(manager, "async_call_later", return_value=lambda: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def results(self):
        return [(h["result"], h["reason"]) for h in self.mgr.history]

    async def test_set_code_rejects_bad_format(self):
        with self.assertRaises(manager.CodeError) as ctx:
            await self.mgr.async_set_code("a", "123", "u", True)
        self.assertEqual(ctx.exception.key, "invalid_code")

    async def test_set_code_unknown_person(self):
        with self.assertRaises(manager.CodeError) as ctx:
            await self.mgr.async_set_code("nobody", "123456", "u", True)
        self.assertEqual(ctx.exception.key, "not_found")

    async def test_code_must_be_unique(self):
        self.mgr.people = lambda: {"a": self.alice, "b": person("b", "bob")}
        await self.mgr.async_set_code("a", "123456", "u", True)
        with self.assertRaises(manager.CodeError) as ctx:
            await self.mgr.async_set_code("b", "123456", "u", True)
        self.assertEqual(ctx.exception.key, "unavailable")
        # Changing your own code to the same value is fine
        await self.mgr.async_set_code("a", "123456", "u", True)

    async def test_non_admin_changes_are_rate_limited(self):
        for _ in range(const.MAX_CHANGES):
            await self.mgr.async_set_code("a", "123456", "u", False)
        with self.assertRaises(manager.CodeError) as ctx:
            await self.mgr.async_set_code("a", "123456", "u", False)
        self.assertEqual(ctx.exception.key, "rate_limited")
        await self.mgr.async_set_code("a", "123456", "u", True)

    async def test_correct_code_grants(self):
        await self.mgr.async_set_code("a", "123456", "u", True)
        await self.mgr.async_handle_code("123456")
        self.assertEqual(self.results(), [(const.RESULT_GRANTED, None)])
        self.assertEqual(self.mgr.history[0]["person_id"], "a")

    async def test_close_is_recorded_and_fires_event(self):
        self.mgr.handle_close()
        self.assertEqual(self.results(), [(const.RESULT_CLOSE, None)])
        self.assertEqual(self.mgr.history[0]["methods"], [const.METHOD_KEYPAD])
        fired = [call.args[0] for call in self.hass.bus.async_fire.call_args_list]
        self.assertEqual(fired, [const.EVENT_ATTEMPT, const.EVENT_CLOSE])

    async def test_close_works_during_lockout_and_is_not_a_failure(self):
        await self.mgr.async_set_code("a", "123456", "u", True)
        for _ in range(const.MAX_FAILURES):
            await self.mgr.async_handle_code("999999")
        self.mgr.handle_close()
        self.assertEqual(self.mgr.history[-1]["result"], const.RESULT_CLOSE)
        self.assertEqual(len(self.mgr._failures), 0)

    async def test_unknown_code_denied(self):
        await self.mgr.async_handle_code("999999")
        self.assertEqual(self.results(), [(const.RESULT_DENIED, "unknown_code")])

    async def test_lockout_after_repeated_failures(self):
        await self.mgr.async_set_code("a", "123456", "u", True)
        for _ in range(const.MAX_FAILURES):
            await self.mgr.async_handle_code("999999")
        self.assertEqual(self.mgr.history[-1]["result"], const.RESULT_LOCKED_OUT)
        # Even the right code is refused while locked out
        await self.mgr.async_handle_code("123456")
        self.assertEqual(self.results()[-1], (const.RESULT_LOCKED_OUT, "locked_out"))

    async def test_clear_code_stops_access(self):
        await self.mgr.async_set_code("a", "123456", "u", True)
        await self.mgr.async_clear_code("a")
        self.assertFalse(self.mgr.has_code("a"))
        await self.mgr.async_handle_code("123456")
        self.assertEqual(self.results(), [(const.RESULT_DENIED, "unknown_code")])

    async def test_both_rule_needs_two_methods(self):
        self.alice.attributes["user_id"] = "uid"
        self.hass.auth.async_get_user = MagicMock(
            side_effect=lambda _id: asyncio.sleep(0, MagicMock(is_active=True))
        )
        await self.mgr.async_set_code("a", "123456", "u", True)
        await self.mgr.async_set_rule("a", const.RULE_BOTH)
        await self.mgr.async_handle_code("123456")
        self.assertEqual(self.results(), [(const.RESULT_AWAITING, None)])
        self.assertTrue(self.mgr._apply_rule(self.alice, const.METHOD_PHONE))
        self.assertEqual(self.mgr.history[-1]["methods"], ["code", "phone"])

    async def test_both_rule_needs_linked_login(self):
        with self.assertRaises(manager.CodeError) as ctx:
            await self.mgr.async_set_rule("a", const.RULE_BOTH)
        self.assertEqual(ctx.exception.key, "no_login")

    async def test_debug_mode_defaults_off_and_can_be_changed(self):
        saves = []

        async def save():
            saves.append(self.mgr.debug_enabled)

        self.mgr._async_save = save
        self.assertFalse(self.mgr.debug_enabled)
        with patch.object(manager, "async_dispatcher_send") as send:
            await self.mgr.async_set_debug_enabled(True)
            self.assertTrue(self.mgr.debug_enabled)
            send.assert_called_once_with(self.hass, const.SIGNAL_SETTINGS)
            # Setting it to what it already is neither saves nor notifies
            await self.mgr.async_set_debug_enabled(True)
            send.assert_called_once()
            await self.mgr.async_set_debug_enabled(False)
        self.assertFalse(self.mgr.debug_enabled)
        self.assertEqual(saves, [True, False])

    async def test_debug_mode_is_saved_with_the_other_settings(self):
        stored = []

        async def fake_save(data):
            stored.append(data)

        saver = MagicMock()
        saver.async_save = fake_save
        self.mgr._store = saver
        del self.mgr._async_save  # use the real method again
        self.mgr.debug_enabled = True
        await self.mgr._async_save()
        self.assertTrue(stored[0]["debug_enabled"])

    async def test_history_is_bounded(self):
        for _ in range(const.HISTORY_LIMIT + 10):
            self.mgr._record(const.RESULT_DENIED, [const.METHOD_CODE])
        self.assertEqual(len(self.mgr.history), const.HISTORY_LIMIT)


if __name__ == "__main__":
    unittest.main()
