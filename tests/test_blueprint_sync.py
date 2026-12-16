import importlib.util
import pathlib
import tempfile
import unittest

_PKG_DIR = pathlib.Path(__file__).parents[1] / "custom_components" / "garage_keypad"
_spec = importlib.util.spec_from_file_location("blueprint_sync", _PKG_DIR / "blueprint_sync.py")
blueprint_sync = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(blueprint_sync)
sync = blueprint_sync.sync_blueprints

REL = "automation/garage_keypad/open.yaml"


class SyncBlueprintsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        self.source = root / "source"
        self.target = root / "config" / "blueprints"
        (self.source / "automation" / "garage_keypad").mkdir(parents=True)
        self.src_file = self.source / REL
        self.dest_file = self.target / REL

    def test_installs_when_missing(self):
        self.src_file.write_text("v1")
        record = sync(self.source, self.target, {})
        self.assertEqual(self.dest_file.read_text(), "v1")
        self.assertIn(REL, record)

    def test_updates_an_untouched_copy(self):
        self.src_file.write_text("v1")
        record = sync(self.source, self.target, {})
        self.src_file.write_text("v2")
        sync(self.source, self.target, record)
        self.assertEqual(self.dest_file.read_text(), "v2")

    def test_keeps_a_copy_the_user_edited(self):
        self.src_file.write_text("v1")
        record = sync(self.source, self.target, {})
        self.dest_file.write_text("mine")
        self.src_file.write_text("v2")
        new_record = sync(self.source, self.target, record)
        self.assertEqual(self.dest_file.read_text(), "mine")
        self.assertEqual(new_record, record)

    def test_keeps_a_file_imported_by_hand(self):
        self.src_file.write_text("v1")
        self.dest_file.parent.mkdir(parents=True)
        self.dest_file.write_text("imported")
        record = sync(self.source, self.target, {})
        self.assertEqual(self.dest_file.read_text(), "imported")
        self.assertNotIn(REL, record)

    def test_adopts_an_identical_file(self):
        self.src_file.write_text("v1")
        self.dest_file.parent.mkdir(parents=True)
        self.dest_file.write_text("v1")
        record = sync(self.source, self.target, {})
        self.assertIn(REL, record)

    def test_ships_the_real_blueprints(self):
        found = {p.name for p in (_PKG_DIR / "blueprints").rglob("*.yaml")}
        self.assertEqual(found, {"open_garage_door.yaml", "close_garage_door.yaml"})


if __name__ == "__main__":
    unittest.main()
