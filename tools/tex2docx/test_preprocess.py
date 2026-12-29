"""LaTeX 转 Word 预处理的离线输入展开检查。"""

import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

_SCRIPT = Path(__file__).resolve().parent / "preprocess.py"
_SPEC = importlib.util.spec_from_file_location("preprocess", _SCRIPT)
_PREPROCESS = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_PREPROCESS)


class Preprocess(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_repeated_input_is_valid(self):
        main = self.root / "main.tex"
        part = self.root / "part.tex"
        part.write_text("part text", encoding="utf-8")
        main.write_text(r"\input{part}\input{part}", encoding="utf-8")
        text, missing = _PREPROCESS.flatten_inputs(str(main))
        self.assertEqual(missing, [])
        self.assertEqual(text, "part textpart text")

    def test_missing_input_returns_failure_marker_without_joining_text(self):
        main = self.root / "main.tex"
        main.write_text(r"left\input{missing}right", encoding="utf-8")
        text, missing = _PREPROCESS.flatten_inputs(str(main))
        self.assertEqual(text, "leftright")
        self.assertEqual(missing, [("missing", "missing.tex")])

    def cli(self, *args):
        return subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                "-W",
                "error::ResourceWarning",
                _SCRIPT,
                "main.tex",
                *args,
            ],
            cwd=self.root,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

    def test_output_cannot_replace_sources(self):
        main = self.root / "main.tex"
        main.write_text(r"before\input{part}after", encoding="utf-8", newline="")
        part = self.root / "part.tex"
        part.write_bytes(b"part")
        (self.root / "alias.tex").hardlink_to(part)
        (self.root / "structure.sty").write_bytes(b"% style")
        original = {path: path.read_bytes() for path in self.root.iterdir()}
        for target in original:
            for flag in ("-o", "--pandoc"):
                with self.subTest(target=target, flag=flag):
                    result = self.cli(flag, target)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn("输出不能覆盖", result.stderr)
                    self.assertNotIn("ResourceWarning", result.stderr)
                    self.assertEqual(
                        original,
                        {path: path.read_bytes() for path in self.root.iterdir()},
                    )
        self.assertIn("输出不能覆盖", self.cli("--pandoc", "main_flat.tex").stderr)

    def test_comment_and_escaped_percent(self):
        (self.root / "main.tex").write_bytes(
            rb"% \input{absent}" + b"\n" + rb"\% \input {part}"
        )
        (self.root / "part.tex").write_bytes(b"expanded")
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"expanded", (self.root / "main_flat.tex").read_bytes())

    def test_incomplete_preview_lists_all_skips_without_export(self):
        (self.root / "main.tex").write_bytes(rb"\input{main}\input{\Root/file}")
        for args in ((), ("--preview", "--pandoc", "x.docx")):
            result = self.cli(*args)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertEqual([path.name for path in self.root.iterdir()], ["main.tex"])
        self.assertIn("cycle-or-depth", result.stderr)
        self.assertIn(r"\Root/file", result.stderr)


if __name__ == "__main__":
    unittest.main()
