"""recorder 作用域内可逆辅助清理的离线检查。"""

import importlib.util
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

_SCRIPT = Path(__file__).resolve().parent / "clean_aux.py"
_SPEC = importlib.util.spec_from_file_location("clean_aux", _SCRIPT)
_CLEAN = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_CLEAN)


class CleanAux(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.build = self.root / "book"
        self.build.mkdir()
        (self.build / "main.tex").write_text("source", encoding="utf-8")
        (self.build / "main.fls").write_text(
            "PWD .\nINPUT main.tex\nOUTPUT main.aux\nOUTPUT main.log\nOUTPUT main.pdf\n",
            encoding="utf-8",
        )
        (self.build / "main.aux").write_text("aux", encoding="utf-8")
        (self.build / "main.log").write_text("keep untracked", encoding="utf-8")
        (self.build / "main.pdf").write_bytes(b"%PDF-fixture")
        (self.build / "untracked.log").write_text(
            "not recorder output", encoding="utf-8"
        )

    def test_only_recorded_untracked_outputs_are_moved_and_verifiable(self):
        with patch.object(_CLEAN, "WORKSPACE", self.root):
            groups = _CLEAN.collect(self.root, with_pdf=True)
            paths = {path.name for items in groups.values() for path, _ in items}
            self.assertEqual(paths, {"main.aux", "main.log", "main.pdf"})
            identities = next(iter(groups.values()))
            removed, failed, _ = _CLEAN.delete_items(identities)
        self.assertEqual((removed, failed), (3, 0))
        self.assertFalse((self.build / "main.aux").exists())
        self.assertFalse((self.build / "main.log").exists())
        self.assertEqual(
            (self.build / "untracked.log").read_text(encoding="utf-8"),
            "not recorder output",
        )
        backup = self.root / ".workbuddy/backup/clean-aux"
        self.assertEqual(len(list(backup.rglob("main.aux"))), 1)
        self.assertEqual(len(list(backup.rglob("main.pdf"))), 1)

    def test_changed_output_after_preview_stays_in_place(self):
        path = self.build / "main.aux"
        identity = _CLEAN.fingerprint(path)
        path.write_text("updated after preview", encoding="utf-8")
        with patch.object(_CLEAN, "WORKSPACE", self.root):
            moved, failed, _ = _CLEAN.delete_items([(path, identity)])
        self.assertEqual((moved, failed), (0, 1))
        self.assertTrue(path.exists())

    def test_panel_rechecks_manifest_before_moving_any_file(self):
        def approve(_prompt):
            (self.build / "main.fls").write_text(
                "OUTPUT main.log\n", encoding="utf-8", newline=""
            )
            return True

        with patch.object(_CLEAN, "WORKSPACE", self.root), patch.dict(
            os.environ, TOOLBOX_CONFIRM="backup"
        ), patch.object(sys, "argv", ["clean_aux.py", "--write"]), patch.object(
            _CLEAN, "confirm", approve
        ):
            self.assertEqual(_CLEAN.main(), 1)
        self.assertTrue((self.build / "main.aux").is_file())
        self.assertTrue((self.build / "main.log").is_file())
        self.assertFalse((self.root / ".workbuddy").exists())

    def test_git_tracking_is_rechecked_after_preview(self):
        env = {
            **os.environ,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
        }

        def git(*args):
            return subprocess.run(
                ["git", *args],
                cwd=self.build,
                env=env,
                check=True,
                capture_output=True,
                encoding="utf-8",
            ).stdout

        git("init", "-b", "fixture")
        git("add", "--", "main.log")
        with patch.object(_CLEAN, "WORKSPACE", self.root):
            targets = next(iter(_CLEAN.collect(self.root, with_pdf=False).values()))
            self.assertEqual([path.name for path, _ in targets], ["main.aux"])
            git("add", "--", "main.aux")
            removed, failed, _ = _CLEAN.delete_items(targets)
        self.assertEqual((removed, failed), (0, 1))
        self.assertEqual((self.build / "main.aux").read_bytes(), b"aux")
        self.assertEqual((self.build / "main.log").read_bytes(), b"keep untracked")
        self.assertEqual(git("ls-files").splitlines(), ["main.aux", "main.log"])


if __name__ == "__main__":
    unittest.main()
