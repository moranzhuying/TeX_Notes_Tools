"""章构建结果与目标保护的隔离回归测试。"""

import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

import build_single as build_single


class BuildTests(unittest.TestCase):
    def setUp(self):
        base = build_single.ROOT / "tmp/build"
        base.mkdir(parents=True, exist_ok=True)
        self.base = Path(tempfile.mkdtemp(prefix="test-chapter-", dir=base))
        self.book = self.base / "book"
        self.book.mkdir()
        (self.book / "main.tex").write_text("keep", encoding="utf-8", newline="")
        self.chapter = {"dir": "chapter", "no": 1, "head": None, "raw": "text"}

    def run_build(self, results, **kwargs):
        def engine(cmd, **unused):
            target = Path(cmd[-1])
            pdf, log = results.pop(0)
            if pdf:
                target.with_suffix(".pdf").write_bytes(pdf)
            if log:
                target.with_suffix(".log").write_text(log, encoding="utf-8", newline="")
            return CompletedProcess(cmd, 1, b"")

        with patch("latex_build.subprocess.run", side_effect=engine):
            return build_single.build(
                self.book, [], self.chapter, output=self.base, **kwargs
            )

    def test_reject_source(self):
        with self.assertRaises(ValueError):
            build_single.build(
                self.book, [], self.chapter, output=self.book / "sub" / ".."
            )
        self.assertEqual((self.book / "main.tex").read_bytes(), b"keep")

    def test_stale_and_missing(self):
        (self.base / "main.pdf").write_bytes(b"%PDF-1.5")
        (self.base / "main.log").write_bytes(b"Output written on main.pdf")
        for pair in [
            (None, None),
            (b"%PDF-", None),
            (b"bad", "Output written on main.pdf"),
            (b"%PDF-", "partial"),
            (b"%PDF-", "! error\nOutput written on main.pdf"),
        ]:
            self.assertEqual(self.run_build([pair])["status"], "failed")

    def test_pass_isolation(self):
        good = (b"%PDF-1.5", "Output written on main.pdf")
        self.assertEqual(self.run_build([good, (None, None)])["status"], "failed")
        self.assertEqual(self.run_build([good], passes=1)["status"], "incomplete")
        report = self.run_build([good, good])
        self.assertEqual(report["status"], "passed")
        self.assertEqual(len({record["log"] for record in report["passes"]}), 2)
        for item in report["passes"]:
            self.assertTrue(Path(item["log"]).is_file())
            self.assertTrue(Path(item["pdf"]).is_file())


if __name__ == "__main__":
    unittest.main()
