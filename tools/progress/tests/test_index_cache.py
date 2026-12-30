"""书架快速遍历与变更语义回归：只读临时书架，不触碰真实笔记。"""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

_PROGRESS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_PROGRESS))
import workbench_daily as daily
from workbench_index import ShelfWalk
from workbench_store import StoreError


class IndexWalkTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="index walk ")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root = self.base / "shelf"
        self.book = self.root / "Book"
        (self.book / "Materials/C1/N1/images").mkdir(parents=True)
        (self.book / "Materials/workbench").mkdir(parents=True)
        (self.book / "Content").mkdir()
        (self.book / "other").mkdir()
        (self.book / "backup").mkdir()
        (self.book / ".git").mkdir()
        watched = [
            "Probe_Content.md",
            "main.tex",
            "unit.tex",
            "README.md",
            "Source.md",
            "main.pdf",
            "Content/1.tex",
            "Materials/C1/N1/record.md",
            "Materials/C1/N1/review.md",
            "Materials/C1/N1/body.md",
            "Materials/C1/N1/proof.md",
            "Materials/workbench/runtime.json",
            "Materials/workbench/book.json",
            "Materials/workbench/summaries.md",
        ]
        for name in watched:
            (self.book / name).write_text("fixture\n", encoding="utf-8")
        ignored = [
            "notes.txt",
            "Materials/C1/N1/images/01.png",
            "other/data.txt",
            "backup/old.tex",
            ".git/inside.tex",
            ".hidden.tex",
            "~temp.tex",
        ]
        for name in ignored:
            (self.book / name).write_text("ignored\n", encoding="utf-8")

    def discover(self, root):
        return sorted(path for path in root.iterdir() if path.is_dir())

    def scan(self):
        return ShelfWalk(self.root, self.discover).scan()

    def test_scan_filters_watched_files_and_directories(self):
        books = self.scan()
        self.assertEqual([item["name"] for item in books], ["Book"])
        item = books[0]
        self.assertEqual(
            set(item["files"]),
            {
                "Probe_Content.md",
                "main.tex",
                "unit.tex",
                "README.md",
                "Source.md",
                "main.pdf",
                "Content/1.tex",
                "Materials/C1/N1/record.md",
                "Materials/C1/N1/review.md",
                "Materials/C1/N1/body.md",
                "Materials/C1/N1/proof.md",
                "Materials/workbench/runtime.json",
                "Materials/workbench/book.json",
                "Materials/workbench/summaries.md",
            },
        )
        self.assertEqual(
            set(item["dirs"]),
            {
                "Content",
                "Materials",
                "Materials/C1",
                "Materials/C1/N1",
                "Materials/C1/N1/images",
                "Materials/workbench",
                "other",
            },
        )
        for value in item["files"].values():
            self.assertEqual(len(value), 2)
            self.assertIsInstance(value[0], int)
            self.assertIsInstance(value[1], int)

    def test_version_uses_files_only_and_matches_sha256_formula(self):
        item = self.scan()[0]
        expected = hashlib.sha256(
            json.dumps(item["files"], sort_keys=True).encode()
        ).hexdigest()
        self.assertEqual(ShelfWalk.version(item["files"]), expected)
        self.assertEqual(len(expected), 64)
        before = ShelfWalk.version(item["files"])
        (self.book / "NewDir").mkdir()
        item = self.scan()[0]
        self.assertIn("NewDir", item["dirs"])
        self.assertEqual(ShelfWalk.version(item["files"]), before)

    def test_scan_avoids_path_resolve_inside_book(self):
        book = self.book.resolve()
        real_resolve = Path.resolve
        inner = []

        def guard(path, *args, **kwargs):
            if path != book and path.is_relative_to(book):
                inner.append(path)
            return real_resolve(path, *args, **kwargs)

        with patch.object(Path, "resolve", guard):
            self.scan()
        self.assertEqual(inner, [], "普通文件与目录不得逐项调用 Path.resolve")

    def test_changes_contract_fields_unchanged(self):
        changes = daily.Changes(self.root, self.discover, ttl=3600)
        first = changes.read()
        self.assertEqual(
            set(first),
            {
                "books",
                "removed_books",
                "added_books",
                "checked_at",
                "cached",
                "response_at",
                "ttl_seconds",
                "method",
            },
        )
        self.assertEqual(
            first["method"],
            "stat元数据签名（路径、mtime_ns、大小）；不是内容hash或审核，保留最近16个版本用于差异比较",
        )
        self.assertFalse(first["cached"])
        book = first["books"][0]
        self.assertEqual(
            set(book),
            {
                "name",
                "version",
                "checked_at",
                "file_count",
                "latest_mtime",
                "changed",
                "comparison_available",
                "added",
                "deleted",
                "modified",
            },
        )
        self.assertEqual(book["file_count"], 14)
        self.assertTrue(changes.read()["cached"])

    def test_symlink_inside_skipped_and_outside_rejected(self):
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "external.tex").write_text("外部哨兵\n", encoding="utf-8")
        try:
            (self.book / "inner-link.tex").symlink_to(self.book / "unit.tex")
            (self.book / "escape.tex").symlink_to(outside / "external.tex")
        except OSError:
            self.skipTest("系统未授予符号链接创建权限")
        files = self.scan()[0]["files"]
        self.assertNotIn("inner-link.tex", files)
        with self.assertRaisesRegex(StoreError, "路径越界"):
            self.scan()


if __name__ == "__main__":
    unittest.main(verbosity=2)
