import tempfile
import unittest
from pathlib import Path

from zombie_survival.config import Config


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "config.json"

    def tearDown(self):
        self.dir.cleanup()

    def test_defaults_without_file(self):
        self.assertFalse(Config(self.path).fullscreen)

    def test_fullscreen_is_persisted(self):
        config = Config(self.path)
        config.fullscreen = True
        config.save()
        self.assertTrue(Config(self.path).fullscreen)
        config.fullscreen = False
        config.save()
        self.assertFalse(Config(self.path).fullscreen)

    def test_corrupt_or_invalid_file_falls_back_to_default(self):
        for content in ("{ not json", "[]", '{"fullscreen": "yes"}', "{}"):
            self.path.write_text(content, encoding="utf-8")
            self.assertFalse(Config(self.path).fullscreen, content)

    def test_unwritable_path_does_not_raise(self):
        config = Config(Path(self.dir.name) / "missing_dir" / "config.json")
        config.fullscreen = True
        config.save()


if __name__ == "__main__":
    unittest.main()
