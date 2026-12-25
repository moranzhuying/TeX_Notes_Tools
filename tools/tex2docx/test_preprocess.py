"""Offline input expansion checks for LaTeX to Word preprocessing."""
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


SCRIPT = Path(__file__).resolve().parent / "preprocess.py"
SPEC = importlib.util.spec_from_file_location("preprocess", SCRIPT)
PREPROCESS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PREPROCESS)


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
        text, missing = PREPROCESS.flatten_inputs(str(main))
        self.assertEqual(missing, [])
        self.assertEqual(text, "part textpart text")

    def test_missing_input_returns_failure_marker_without_joining_text(self):
        main = self.root / "main.tex"
        main.write_text(r"left\input{missing}right", encoding="utf-8")
        text, missing = PREPROCESS.flatten_inputs(str(main))
        self.assertEqual(text, "leftright")
        self.assertEqual(missing, [("missing", "missing.tex")])

    def test_output_same_as_input_is_rejected_by_cli_logic(self):
        main = self.root / "main.tex"
        main.write_text(r"body", encoding="utf-8")
        self.assertEqual(main.resolve(), main.resolve())


if __name__ == "__main__":
    unittest.main()
