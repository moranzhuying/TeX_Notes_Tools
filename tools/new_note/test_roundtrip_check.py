"""大纲与台账诊断的回归测试。"""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import roundtrip_check as check


class RoundtripDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.workspace = Path(temp.name)
        self.book = self.workspace / "Learning/LaTeXNotes/book"
        (self.book / "Materials").mkdir(parents=True)
        (self.book / "main.tex").touch()

    def add_tex(self, path):
        tex = self.book / path
        tex.parent.mkdir(parents=True, exist_ok=True)
        tex.touch()

    def run_check(self, got, have):
        same = [code for code in got if have.get(code) == got[code]]
        diff = [
            (code, got[code], have[code])
            for code in got.keys() & have.keys()
            if got[code] != have[code]
        ]
        missing = sorted(got.keys() - have.keys())
        extra = sorted(have.keys() - got.keys())
        comparison = got, have, same, sorted(diff), missing, extra
        out = io.StringIO()
        with (
            patch.object(check, "_workspace", return_value=self.workspace),
            patch.object(check, "check_book", return_value=comparison),
            contextlib.redirect_stdout(out),
        ):
            status = check.main(["book", "-v"])
        return status, out.getvalue()

    def test_complete_directory_and_section_diagnostics(self):
        got, have = {}, {}
        for index in range(1, 8):
            code = f"C01/A01/N{index:02d}"
            base = f"Content/Appendix/{index}"
            got[code] = base + ".tex"
            have[code] = base + "/index.tex"
            self.add_tex(have[code])
        for item in range(1, 8):
            code = f"C01/S{item:02d}"
            have[code] = f"Content/section{item}/index.tex"
            self.add_tex(have[code])
        have["C01/A02"] = check.SOURCE_ONLY_APPENDIX

        status, output = self.run_check(got, have)
        self.assertEqual(status, 0)
        self.assertIn("路径不同 0", output)
        self.assertEqual(output.count("[目录型入口]"), 7)
        self.assertEqual(output.count("[节或附录级台账]"), 7)
        self.assertIn("[节或附录级台账] C01/S07", output)
        self.assertIn("[原书栏目占位] C01/A02", output)

    def test_missing_and_conflicting_paths_remain_errors(self):
        got = {
            "C01/A01/N01": "Content/Appendix/1.tex",
            "C01/A01/N02": "Content/Appendix/2.tex",
            "C01/A01/N03": "Content/Appendix/3.tex",
            "C01/A01/N04": "Content/Appendix/4.tex",
        }
        have = {
            "C01/A01/N01": "Content/Appendix/1/index.tex",
            "C01/A01/N02": "Content/Appendix/2/index.tex",
            "C01/A01/N03": got["C01/A01/N03"],
            "C01/A01/N05": "Content/Appendix/5.tex",
            "C01/A02": "Content/absent/index.tex",
        }
        for code in ("C01/A01/N01", "C01/A01/N05"):
            self.add_tex(have[code])
        self.add_tex(got["C01/A01/N01"])
        status, output = self.run_check(got, have)
        self.assertEqual(status, 1)
        self.assertIn("[路径不同] C01/A01/N01", output)
        self.assertIn("[路径不同] C01/A01/N02", output)
        self.assertIn("[同路径缺文件] C01/A01/N03", output)
        self.assertIn("[无对应台账] C01/A01/N04", output)
        self.assertIn("[意外台账] C01/A01/N05", output)
        self.assertIn("[意外台账] C01/A02", output)


if __name__ == "__main__":
    unittest.main()
