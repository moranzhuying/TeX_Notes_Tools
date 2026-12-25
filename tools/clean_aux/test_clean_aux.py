"""Offline checks for recorder-scoped, reversible auxiliary cleanup."""
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parent / "clean_aux.py"
SPEC = importlib.util.spec_from_file_location("clean_aux", SCRIPT)
CLEAN = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CLEAN)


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
        (self.build / "untracked.log").write_text("not recorder output", encoding="utf-8")

    def test_only_recorded_untracked_outputs_are_moved_and_verifiable(self):
        with patch.object(CLEAN, "WORKSPACE", self.root):
            groups = CLEAN.collect(self.root, with_pdf=True)
            paths = {path.name for items in groups.values() for path, _ in items}
            self.assertEqual(paths, {"main.aux", "main.log", "main.pdf"})
            identities = next(iter(groups.values()))
            removed, failed, _ = CLEAN.delete_items(identities)
        self.assertEqual((removed, failed), (3, 0))
        self.assertFalse((self.build / "main.aux").exists())
        self.assertFalse((self.build / "main.log").exists())
        self.assertEqual((self.build / "untracked.log").read_text(encoding="utf-8"), "not recorder output")
        backup = self.root / ".workbuddy/backup/clean-aux"
        self.assertEqual(len(list(backup.rglob("main.aux"))), 1)
        self.assertEqual(len(list(backup.rglob("main.pdf"))), 1)

    def test_changed_output_after_preview_stays_in_place(self):
        path = self.build / "main.aux"
        identity = CLEAN.fingerprint(path)
        path.write_text("updated after preview", encoding="utf-8")
        with patch.object(CLEAN, "WORKSPACE", self.root):
            moved, failed, _ = CLEAN.delete_items([(path, identity)])
        self.assertEqual((moved, failed), (0, 1))
        self.assertTrue(path.exists())


if __name__ == "__main__":
    unittest.main()
