"""在固定目录布局的隔离副本上演练同步。"""

import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import preamble_sync as sync


class PreambleSyncTests(unittest.TestCase):
    def setUp(self):
        work = Path(__file__).resolve().parents[3] / "tmp/build"
        work.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(prefix="preamble-test-", dir=work)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.manifest = self.root / "baseline.json"
        self.fork = Path("Learning/LaTeXTemplate/Math-Article-Writing/preamble")
        for base in (sync.SOURCE, *sync.TARGETS, self.fork):
            self.write(base / "layout.tex", b"% initial layout\n")
            self.write(base / "layout/colors.tex", b"% initial colors\n")
        self.call(sync.baseline, self.root, self.manifest)

    def write(self, relative, data):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def call(self, function, *args):
        with redirect_stdout(StringIO()):
            return function(*args)

    def plan(self):
        return sync.make_plan(self.root, self.manifest)[0]

    def test_workspace_selection(self):
        with patch.object(
            sync.app_paths, "workspace", return_value=self.root
        ) as configured:
            self.assertEqual(self.call(sync.main, ["check"]), 0)
            configured.assert_called_once_with()
        with patch.object(sync.app_paths, "workspace", side_effect=AssertionError):
            self.assertEqual(
                self.call(sync.main, ["--root", str(self.root), "check"]), 0
            )

    def apply(self, plan):
        token = sync.digest(sync.json_bytes(plan))
        self.call(sync.apply, self.root, self.manifest, token)

    def archives(self):
        return sorted((self.root / sync.BACKUP_ROOT).glob("transaction-*"))

    def test_preview_and_apply_recursively_with_exact_backups(self):
        self.write(sync.SOURCE / "layout/colors.tex", b"% new colors\n")
        self.write(sync.SOURCE / "layout/spacing/math.tex", b"% spacing\n")
        plan = self.plan()
        self.assertEqual(len(plan["edits"]), 22)
        self.assertFalse(self.archives())
        self.assertEqual(
            (self.root / sync.TARGETS[0] / "layout/colors.tex").read_bytes(),
            b"% initial colors\n",
        )
        self.apply(plan)
        self.assertFalse(self.plan()["edits"])
        (archive,) = self.archives()
        self.assertEqual(json.loads((archive / "plan.json").read_bytes()), plan)
        self.assertEqual(len((archive / "applied.jsonl").read_bytes().splitlines()), 22)
        self.assertTrue((archive / "complete").is_file())
        for target in sync.TARGETS:
            self.assertEqual(
                (archive / "before" / target / "layout/colors.tex").read_bytes(),
                b"% initial colors\n",
            )
            self.assertFalse(
                (archive / "before" / target / "layout/spacing/math.tex").exists()
            )
        self.assertEqual(
            (self.root / self.fork / "layout/colors.tex").read_bytes(),
            b"% initial colors\n",
        )
        self.assertFalse((self.root / self.fork / "layout/spacing/math.tex").exists())

    def test_drift_blocks_entire_batch(self):
        self.write(sync.SOURCE / "layout/colors.tex", b"% new colors\n")
        self.write(sync.TARGETS[2] / "layout/colors.tex", b"% local colors\n")
        with self.assertRaisesRegex(sync.Conflict, "超出基线"):
            self.plan()
        self.assertFalse(self.archives())
        self.assertEqual(
            (self.root / sync.TARGETS[1] / "layout/colors.tex").read_bytes(),
            b"% initial colors\n",
        )

    def test_extra_file_blocks_and_is_preserved(self):
        custom = sync.TARGETS[2] / "layout/local.tex"
        self.write(custom, b"% local\n")
        with self.assertRaisesRegex(sync.Conflict, "local.tex"):
            self.plan()
        self.assertEqual((self.root / custom).read_bytes(), b"% local\n")

    def test_old_plan_stops_if_only_source_changes(self):
        self.write(sync.SOURCE / "layout/colors.tex", b"% revision one\n")
        plan = self.plan()
        self.write(sync.SOURCE / "layout/colors.tex", b"% revision two\n")
        with self.assertRaisesRegex(sync.Conflict, "SHA256 不匹配"):
            self.apply(plan)
        self.assertFalse(self.archives())

    def test_existing_state_can_resume_after_a_write_failure(self):
        self.write(sync.SOURCE / "layout/colors.tex", b"% new colors\n")
        plan = self.plan()
        replace = sync.replace_file

        def fail_on_second(path, contents, staging):
            if path == self.root / sync.TARGETS[1] / "layout/colors.tex":
                raise OSError("simulated sharing violation")
            replace(path, contents, staging)

        with patch.object(sync, "replace_file", side_effect=fail_on_second):
            with self.assertRaisesRegex(OSError, "sharing violation"):
                self.apply(plan)
        (interrupted,) = self.archives()
        self.assertEqual(
            len((interrupted / "applied.jsonl").read_bytes().splitlines()), 1
        )
        self.assertFalse((interrupted / "complete").exists())
        self.assertEqual(len(list((interrupted / "before").rglob("colors.tex"))), 11)
        self.assertEqual(len(self.plan()["edits"]), 10)
        self.apply(self.plan())
        self.assertFalse(self.plan()["edits"])

    def test_source_removal_rejected(self):
        (self.root / sync.SOURCE / "layout/colors.tex").rename(
            self.root / "saved-colors.tex"
        )
        with self.assertRaisesRegex(sync.Conflict, "删除或移动"):
            self.plan()
        self.assertTrue((self.root / sync.TARGETS[0] / "layout/colors.tex").is_file())

    def test_no_clobber_baseline(self):
        before = self.manifest.read_bytes()
        with self.assertRaises(FileExistsError):
            self.call(sync.baseline, self.root, self.manifest)
        self.assertEqual(self.manifest.read_bytes(), before)

    def test_source_snapshot_can_be_registered_after_template_edit(self):
        previous = self.root / "previous"
        self.write(Path("previous/layout.tex"), b"% initial layout\n")
        self.write(Path("previous/layout/colors.tex"), b"% initial colors\n")
        self.write(sync.SOURCE / "layout/colors.tex", b"% new colors\n")
        renamed_manifest = self.root / "other-baseline.json"
        self.call(sync.baseline, self.root, renamed_manifest, previous)
        self.assertEqual(self.manifest.read_bytes(), renamed_manifest.read_bytes())

    def test_hardlinked_component_is_rejected(self):
        source = self.root / sync.SOURCE / "layout/colors.tex"
        target = self.root / sync.TARGETS[0] / "layout/alias.tex"
        try:
            target.hardlink_to(source)
        except OSError as error:
            self.skipTest(f"Hard links unavailable: {error}")
        with self.assertRaisesRegex(sync.Conflict, "硬链接"):
            self.plan()


if __name__ == "__main__":
    unittest.main()
