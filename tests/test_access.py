import importlib.util
import pathlib
import sys
import unittest

# Load access.py directly: the package __init__ needs Home Assistant installed.
_path = pathlib.Path(__file__).parents[1] / "custom_components" / "garage_keypad" / "access.py"
_spec = importlib.util.spec_from_file_location("access", _path)
access = importlib.util.module_from_spec(_spec)
sys.modules["access"] = access  # dataclasses looks the module up here
_spec.loader.exec_module(access)

SALT = "abc123"


def people():
    return [
        {"person": "person.alice", "pin_hash": access.hash_pin(SALT, "1234")},
        {"person": "person.bob", "pin_hash": access.hash_pin(SALT, "98765")},
        {"person": "person.carol", "pin_hash": None},
    ]


class PinTests(unittest.TestCase):
    def test_valid_pin(self):
        for good in ("1234", "12345678"):
            self.assertTrue(access.valid_pin(good))
        for bad in ("", "123", "123456789", "12a4", "12 4", "1234\n"):
            self.assertFalse(access.valid_pin(bad), bad)

    def test_match(self):
        self.assertEqual(access.find_person_by_pin(SALT, people(), "1234"), "person.alice")
        self.assertEqual(access.find_person_by_pin(SALT, people(), "98765"), "person.bob")

    def test_no_match(self):
        self.assertIsNone(access.find_person_by_pin(SALT, people(), "0000"))
        self.assertIsNone(access.find_person_by_pin(SALT, people(), "abcd"))
        self.assertIsNone(access.find_person_by_pin("othersalt", people(), "1234"))

    def test_person_without_pin_never_matches(self):
        self.assertIsNone(access.find_person_by_pin(SALT, [{"person": "p", "pin_hash": None}], "1234"))


class ChannelTests(unittest.TestCase):
    def test_counts_and_reset(self):
        c = access.Channel()
        c.begin()
        self.assertEqual(c.result, "entered")
        c.finish(False, "Unknown")
        c.finish(False, "Bob")
        self.assertEqual((c.result, c.person, c.failures), ("rejected", "Bob", 2))
        c.finish(True, "Alice")
        self.assertEqual((c.result, c.person, c.failures), ("accepted", "Alice", 0))

    def test_roundtrip(self):
        c = access.Channel()
        c.finish(False, "")
        again = access.Channel.from_dict(c.as_dict())
        self.assertEqual(again, c)
        self.assertEqual(again.person, "Unknown")
        self.assertEqual(access.Channel.from_dict(None), access.Channel())


if __name__ == "__main__":
    unittest.main()
