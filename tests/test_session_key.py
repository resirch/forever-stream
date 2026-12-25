"""Run with: python3 -m unittest discover tests"""
import os
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.session_key import PUBLISHED_KEY, load_session_key


class SessionKeyTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "data", "session_key")

    def test_random_key_survives_a_restart(self):
        key = load_session_key("", self.path)
        self.assertGreaterEqual(len(key), 64)
        self.assertEqual(load_session_key("", self.path), key)
        self.assertNotEqual(load_session_key("", self.path + "2"), key)
        self.assertEqual(sorted(os.listdir(os.path.dirname(self.path))), ["session_key", "session_key2"])

    def test_configured_key_is_used_and_not_stored(self):
        self.assertEqual(load_session_key(" my-own-key ", self.path), "my-own-key")
        self.assertFalse(os.path.exists(self.path))

    def test_published_key_is_never_used(self):
        with self.assertLogs("src.session_key", "WARNING"):
            self.assertNotEqual(load_session_key(PUBLISHED_KEY, self.path), PUBLISHED_KEY)

    def test_empty_or_short_file_is_replaced(self):
        os.makedirs(os.path.dirname(self.path))
        for content in ("", "short", PUBLISHED_KEY):
            with open(self.path, "w", encoding="utf-8") as handle:
                handle.write(content)
            key = load_session_key("", self.path)
            self.assertGreaterEqual(len(key), 64)
            self.assertEqual(load_session_key("", self.path), key)

    def test_unwritable_folder_still_gets_a_random_key(self):
        with patch("src.session_key.os.open", side_effect=PermissionError("read-only")):
            with self.assertLogs("src.session_key", "WARNING"):
                first = load_session_key("", self.path)
                second = load_session_key("", self.path)
        self.assertGreaterEqual(len(first), 64)
        self.assertNotEqual(first, second)

    def test_file_is_created_for_the_owner_only(self):
        with patch("src.session_key.os.open", wraps=os.open) as opened:
            load_session_key("", self.path)
        _path, flags, mode = opened.call_args.args
        self.assertTrue(flags & os.O_EXCL)
        self.assertEqual(mode, 0o600)

    @unittest.skipIf(os.name == "nt", "Windows has no owner-only file mode")
    def test_open_permissions_are_tightened(self):
        load_session_key("", self.path)
        os.chmod(self.path, 0o644)
        load_session_key("", self.path)
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o600)


if __name__ == "__main__":
    unittest.main()
