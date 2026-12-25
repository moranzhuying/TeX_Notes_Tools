"""Regression tests using isolated, deliberately invalid logs and PDF headers."""
from pathlib import Path
import tempfile
import unittest

from template_check import ROOT, inspect


class LogTests(unittest.TestCase):
    def setUp(self):
        build = ROOT / "tmp/build"
        build.mkdir(exist_ok=True, parents=True)
        self.log = Path(tempfile.mkdtemp(dir=build, prefix="log-test-")) / "main.log"
        self.pdf = self.log.with_suffix(".pdf")

    def read(self, line):
        self.log.write_text(line + "\nOutput written on main.pdf (1 page).\n",
                            encoding="utf-8", newline="")
        return inspect(self.log)

    def test_pdf(self):
        self.assertTrue(inspect(self.log))
        self.assertTrue(self.read(""))
        self.pdf.write_bytes(b"bad")
        self.assertTrue(self.read(""))
        self.pdf.write_bytes(b"%PDF-1.5\n")
        self.assertEqual(self.read("Package: references"), [])
        self.log.write_text("partial\n", encoding="utf-8", newline="")
        self.assertTrue(inspect(self.log))

    def test_diagnostics(self):
        self.pdf.write_bytes(b"%PDF-1.5\n")
        for name, line in (
            ("reference", "LaTeX Warning: Reference 'a' undefined"),
            ("reference", "LaTeX Warning: There were undefined references."),
            ("reference", "LaTeX Warning: Citation 'a' undefined"),
            ("reference", "No file ../main.aux"),
            ("duplicate", "LaTeX Warning: Label 'a' multiply defined."),
            ("duplicate", "LaTeX Warning: There were multiply-defined labels."),
            ("overflow", r"Overfull \hbox (2pt too wide)"),
            ("overflow", r"Overfull \vbox (3pt too high)"),
            ("glyph", "Missing character: There is no 字"),
            ("error", "! LaTeX Error: bad input"),
        ):
            with self.subTest(line=line):
                findings = self.read(line)
                self.assertEqual(len(findings), 1)
                self.assertTrue(findings[0].startswith(name))


if __name__ == "__main__":
    unittest.main()
