"""Offline path and failure checks for PDF conversion planning."""
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parent / "pdf_upright.py"
SPEC = importlib.util.spec_from_file_location("pdf_upright", SCRIPT)
PDF = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PDF)


class PdfUpright(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def row(self, name, sideways=True):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"%PDF-fixture")
        return str(path), {"sideways": sideways, "pages": 1}

    def test_same_name_inputs_keep_relative_output_paths(self):
        rows = [self.row("one/slides.pdf"), self.row("two/slides.pdf")]
        plan = PDF.output_plan(rows, self.root / "out", in_place=False)
        self.assertEqual([dst.relative_to(self.root / "out").as_posix() for _, dst, _ in plan],
                         ["one/slides.pdf", "two/slides.pdf"])

    def test_existing_destination_blocks_before_conversion(self):
        rows = [self.row("one/slides.pdf")]
        out = self.root / "out"
        out.mkdir()
        (out / "slides.pdf").write_bytes(b"existing")
        with patch("builtins.print"):
            done, failed = PDF.run_convert(rows, out, assume_yes=True)
        self.assertEqual((done, failed), (0, 1))
        self.assertEqual((out / "slides.pdf").read_bytes(), b"existing")

    def test_conversion_exception_is_nonzero_failure(self):
        rows = [self.row("slides.pdf")]
        with patch.object(PDF, "convert", side_effect=RuntimeError("fixture failure")):
            done, failed = PDF.run_convert(rows, self.root / "out", assume_yes=True)
        self.assertEqual((done, failed), (0, 1))


if __name__ == "__main__":
    unittest.main()
