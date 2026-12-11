import importlib.util
import pathlib
import sys
import unittest

_path = pathlib.Path(__file__).parents[1] / "custom_components" / "garage_keypad" / "versions.py"
_spec = importlib.util.spec_from_file_location("versions", _path)
versions = importlib.util.module_from_spec(_spec)
sys.modules["versions"] = versions
_spec.loader.exec_module(versions)


class FirmwareVersionTests(unittest.TestCase):
    def test_project_format(self):
        self.assertEqual(
            versions.parse_firmware_version("garage_keypad", "0.1.0 (ESPHome 2026.11.3)"), "0.1.0"
        )

    def test_suffix_alone_is_enough(self):
        self.assertEqual(versions.parse_firmware_version(None, "0.2.0 (ESPHome 2026.11.3)"), "0.2.0")

    def test_manufacturer_alone_is_enough(self):
        self.assertEqual(versions.parse_firmware_version("garage_keypad", "0.3.1"), "0.3.1")

    def test_plain_esphome_version_is_not_ours(self):
        # A device with no project reports only ESPHome's version
        self.assertIsNone(versions.parse_firmware_version("espressif", "2026.11.3"))
        self.assertIsNone(versions.parse_firmware_version(None, "2026.11.3"))

    def test_other_project_is_not_ours(self):
        self.assertIsNone(versions.parse_firmware_version("someone", "1.0.0 (ESPHome 2026.11.3)"))

    def test_missing(self):
        self.assertIsNone(versions.parse_firmware_version("garage_keypad", None))
        self.assertIsNone(versions.parse_firmware_version("garage_keypad", ""))

    def test_status(self):
        f = versions.firmware_status
        self.assertEqual(f("garage_keypad", "0.1.0 (ESPHome 1)", "0.1.0"), (versions.OK, "0.1.0"))
        self.assertEqual(f("garage_keypad", "0.1.0 (ESPHome 1)", "0.2.0"), (versions.MISMATCH, "0.1.0"))
        self.assertEqual(f("espressif", "2026.11.3", "0.1.0"), (versions.UNKNOWN, None))


if __name__ == "__main__":
    unittest.main()
