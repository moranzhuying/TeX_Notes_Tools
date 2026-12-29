"""目录编号与材料目录的回归测试。"""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from materials_check import check_toc, toc_units


class TocUnitsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.notes = Path(temp.name)

    def write_toc(self, book, toc_body):
        folder = self.notes / book
        folder.mkdir()
        with (folder / "TOC.md").open("w", encoding="utf-8", newline="") as output:
            output.write(toc_body)
        return folder / "Materials"

    def test_starred_plain_and_compound_numbers(self):
        book = "Commutative_Algebra"
        self.write_toc(
            book,
            """### 第 VIII 章 Dimension
#### § 5. Regular local rings
| 目 | 标题 | 印页 |
| --- | --- | --- |
| 4 | Ordinary item | VIII.59 |
| *5 | Optional item | VIII.60 |
| *5.6 | Optional item with section prefix | VIII.62 |
| * note | Annotation | VIII.64 |
""",
        )
        self.assertEqual(
            toc_units(book, self.notes),
            {
                (1, 5, 4): "Ordinary item",
                (1, 5, 5): "Optional item",
                (1, 5, 6): "Optional item with section prefix",
            },
        )

    def test_examples_preserve_title_and_numbering_until_next_section(self):
        book = "Integral_Theory"
        self.write_toc(
            book,
            """### 第 I 章 First chapter
### 第 VII 章 Haar Measure
#### § 3. Applications and examples
| 目 | 标题 | 印页 |
| 1 | Compact groups | VII.53 |
| 2 | Triviality | VII.55 |
| 3 | Examples | VII.60 |
| 1 | General Linear group | VII.60 |
| 2 | Affine group | VII.61 |
| 7 | Iwasawa decomposition | VII.69 |
| 8 | Spaces of hermitian forms | VII.72 |
#### § 4. Other examples
| 目 | 标题 | 印页 |
| 1 | Examples | VII.80 |
| *2 | Optional item | VII.81 |
""",
        )
        self.assertEqual(
            toc_units(book, self.notes),
            {
                (7, 3, 1): "Compact groups",
                (7, 3, 2): "Triviality",
                (7, 3, 3): "General Linear group",
                (7, 3, 4): "Affine group",
                (7, 3, 9): "Iwasawa decomposition",
                (7, 3, 10): "Spaces of hermitian forms",
                (7, 4, 1): "Examples",
                (7, 4, 2): "Optional item",
            },
        )

    def test_missing_examples_and_starred_items_are_errors(self):
        book = "Integral_Theory"
        materials = self.write_toc(
            book,
            """### 第 I 章 First chapter
### 第 VII 章 Haar Measure
#### § 3. Applications and examples
| 目 | 标题 | 印页 |
| 1 | Compact groups | VII.53 |
| 2 | Triviality | VII.55 |
| 3 | Examples | VII.60 |
| 1 | General Linear group | VII.60 |
| 7 | Iwasawa decomposition | VII.69 |
### 第 IX 章 Measures
#### § 6. Promeasures and measures
| 目 | 标题 | 印页 |
| *12 | Relations | IX.99 |
""",
        )
        for item in (1, 2, 3, 4):
            (materials / f"C07/S03/N{item:02d}").mkdir(parents=True)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            issues = check_toc(book, materials, self.notes)
        self.assertEqual(issues, [f"{book} 缺 (7, 3, 9)", f"{book} 缺 (9, 6, 12)"])
        self.assertIn("多 C07/S03/N04", output.getvalue())

    def test_appendices_are_reported_separately_and_missing_item_is_an_error(self):
        book = "Lie_Groups_and_Lie_Algebras"
        materials = self.write_toc(
            book,
            """### 第 I 章 Lie Algebras
#### § 1. Definition of Lie algebras
| 目 | 标题 | 印页 |
| 1 | Definition | 1 |
""",
        )
        (materials / "C01/S01/N01").mkdir(parents=True)
        for section, numbers in (
            ("C04/S03", (1, 2, 3)),
            ("C07/S06", (1, 2)),
            ("C09/S10", (1, 3, 4)),
            ("C09/S11", (1, 2)),
        ):
            for number in numbers:
                (materials / f"{section}/N{number:02d}").mkdir(parents=True)
        (materials / "C09/S10/N02").touch()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            issues = check_toc(book, materials, self.notes)
        self.assertEqual(issues, [f"{book} 缺 (9, 10, 2)"])
        self.assertIn("TOC 1 目，磁盘 1 目", output.getvalue())
        self.assertIn("编号附录 10 目，磁盘 10 目", output.getvalue())
        self.assertIn("多 C09/S10/N04", output.getvalue())


if __name__ == "__main__":
    unittest.main()
