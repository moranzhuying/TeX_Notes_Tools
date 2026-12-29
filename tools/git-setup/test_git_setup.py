"""不改动用户 SSH 目录的离线配置测试。"""

import importlib.util
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

_SCRIPT = Path(__file__).resolve().parent / "git_setup.py"
_SPEC = importlib.util.spec_from_file_location("git_setup", _SCRIPT)
_GIT_SETUP = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_GIT_SETUP)


class GitSetup(unittest.TestCase):
    def test_noninteractive_test_flag_does_not_read_stdin(self):
        for test_flag in ([], ["--test"]):
            with self.subTest(test=test_flag), TemporaryDirectory() as tmp:
                home = Path(tmp)
                argv = [str(_SCRIPT), "--ssh", "--write-443", *test_flag]
                with patch.object(
                    _GIT_SETUP.Path, "home", return_value=home
                ), patch.object(_GIT_SETUP.sys, "argv", argv), patch.object(
                    _GIT_SETUP, "test_connection", return_value=True
                ) as connection, patch(
                    "builtins.input",
                    side_effect=AssertionError("attempted to read stdin"),
                ):
                    self.assertEqual(_GIT_SETUP.main(), 0)
                self.assertEqual(connection.call_count, int(bool(test_flag)))
                self.assertIn(
                    "Port 443", (home / ".ssh/config").read_text(encoding="utf-8")
                )

    def test_ssh_config_update_preserves_match_boundary(self):
        original = "Host github.com\n    User git\nMatch host github.com\n    Port 22\n"
        updated, state = _GIT_SETUP.ensure_github_443(original)
        self.assertEqual(state, "patched")
        self.assertIn("HostName ssh.github.com", updated)
        self.assertIn("Match host github.com\n    Port 22", updated)


if __name__ == "__main__":
    unittest.main()
