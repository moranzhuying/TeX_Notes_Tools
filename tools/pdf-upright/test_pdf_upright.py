"""PDF 转换计划的离线路径与失败检查。"""

import importlib.util
import io
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

_SCRIPT = Path(__file__).resolve().parent / "pdf_upright.py"
_SPEC = importlib.util.spec_from_file_location("pdf_upright", _SCRIPT)
_PDF = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_PDF)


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
        plan = _PDF.output_plan(rows, self.root / "out", in_place=False)
        self.assertEqual(
            [dst.relative_to(self.root / "out").as_posix() for _, dst, _ in plan],
            ["one/slides.pdf", "two/slides.pdf"],
        )

    def test_panel_confirms_actual_mapping_and_cancel_leaves_original(self):
        row = self.row("one/课件.pdf")
        source = Path(row[0])
        out = self.root / "out"
        for action, args, target in (
            ("convert", ["-o", str(out)], out / source.name),
            ("replace", ["--in-place"], source),
        ):
            with patch.dict(os.environ, TOOLBOX_CONFIRM=action), patch.object(
                _PDF, "preflight", return_value=[row]
            ), patch("builtins.input", return_value=""), patch(
                "sys.stderr", new_callable=io.StringIO
            ) as stream:
                self.assertEqual(_PDF.cli([str(source), *args]), 3)
            self.assertEqual(
                json.loads(stream.getvalue().split(" ", 1)[1]),
                {
                    "action": action,
                    "files": [str(source)],
                    "destinations": [str(target)],
                },
            )
            self.assertEqual(source.read_bytes(), b"%PDF-fixture")
            self.assertFalse(out.exists())

    def test_existing_destination_blocks_before_conversion(self):
        rows = [self.row("one/slides.pdf")]
        out = self.root / "out"
        out.mkdir()
        (out / "slides.pdf").write_bytes(b"existing")
        with patch("builtins.print"):
            done, failed = _PDF.run_convert(rows, out, assume_yes=True)
        self.assertEqual((done, failed), (0, 1))
        self.assertEqual((out / "slides.pdf").read_bytes(), b"existing")

    def test_conversion_exception_is_nonzero_failure(self):
        rows = [self.row("slides.pdf")]
        with patch.object(_PDF, "convert", side_effect=RuntimeError("fixture failure")):
            done, failed = _PDF.run_convert(rows, self.root / "out", assume_yes=True)
        self.assertEqual((done, failed), (0, 1))

    def test_conflicting_output_parent_blocks_entire_plan(self):
        rows = [self.row("one/slides.pdf"), self.row("two/slides.pdf")]
        out = self.root / "out"
        out.mkdir()
        (out / "two").write_bytes(b"existing file")
        with patch.object(_PDF, "convert", return_value={"fixed": 1}) as convert:
            self.assertEqual(_PDF.run_convert(rows, out, assume_yes=True), (0, 1))
        convert.assert_not_called()
        self.assertFalse((out / "one").exists())
        self.assertEqual((out / "two").read_bytes(), b"existing file")

    def test_partial_conversion_returns_nonzero_and_keeps_completed_output(self):
        rows = [self.row("one/slides.pdf"), self.row("two/slides.pdf")]
        out = self.root / "out"

        def convert(source, target, ccw):
            if Path(source).parent.name == "two":
                raise OSError("second conversion failed")
            Path(target).write_bytes(b"%PDF-fixed-fixture")
            return {"fixed": 1}

        with patch.object(_PDF, "preflight", return_value=rows), patch.object(
            _PDF, "convert", side_effect=convert
        ):
            self.assertEqual(
                _PDF.cli([*(source for source, _ in rows), "--out", str(out), "--yes"]),
                1,
            )
        self.assertEqual((out / "one/slides.pdf").read_bytes(), b"%PDF-fixed-fixture")
        self.assertFalse((out / "two/slides.pdf").exists())
        for source, _ in rows:
            self.assertEqual(Path(source).read_bytes(), b"%PDF-fixture")

    def test_unreadable_pdf_is_cli_failure_for_previews_and_writes(self):
        source, _ = self.row("invalid.pdf")
        modes = ([], ["--dry"], ["--out", str(self.root / "out"), "--yes"])
        for mode in modes:
            with self.subTest(mode=mode), patch.object(
                _PDF, "analyze", side_effect=ValueError("invalid PDF")
            ):
                self.assertEqual(_PDF.cli([source, *mode]), 1)
        self.assertEqual(Path(source).read_bytes(), b"%PDF-fixture")
        self.assertFalse((self.root / "out").exists())

    def test_cli_rejects_conflicting_write_modes(self):
        source, _ = self.row("slides.pdf")
        with patch.object(_PDF, "preflight") as preflight:
            self.assertEqual(
                _PDF.cli(
                    [source, "--in-place", "--out", str(self.root / "out"), "--yes"]
                ),
                1,
            )
        preflight.assert_not_called()
        self.assertEqual(Path(source).read_bytes(), b"%PDF-fixture")


if __name__ == "__main__":
    unittest.main()
