"""Offline configuration tests without touching the user's SSH directory."""
import importlib.util
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parent / "git_setup.py"
SPEC = importlib.util.spec_from_file_location("git_setup", SCRIPT)
GIT_SETUP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GIT_SETUP)


class GitSetup(unittest.TestCase):
    def test_noninteractive_test_flag_does_not_read_stdin(self):
        class NoInput:
            def __call__(self, *_args):
                raise AssertionError("noninteractive command attempted to read input")

        with patch.object(GIT_SETUP, "test_connection", return_value=True):
            with patch("builtins.input", NoInput()):
                self.assertEqual(GIT_SETUP.config_ssh(gen_key=False, write_443=False, test=True), 0)

    def test_ssh_config_update_preserves_match_boundary(self):
        original = "Host github.com\n    User git\nMatch host github.com\n    Port 22\n"
        updated, state = GIT_SETUP.ensure_github_443(original)
        self.assertEqual(state, "patched")
        self.assertIn("HostName ssh.github.com", updated)
        self.assertIn("Match host github.com\n    Port 22", updated)


if __name__ == "__main__":
    unittest.main()
