"""书架快速遍历与变更语义回归：只读临时书架，不触碰真实笔记。"""

import hashlib
import json
import os
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

_PROGRESS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_PROGRESS))
import workbench_daily as daily
import workbench_readonly
from workbench_index import ShelfWalk
from workbench_server import Server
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


class IndexStoreTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="index store ")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root = self.base / "workspace"
        self.shelf = self.root / "Learning/LaTeXNotes"
        self.cache = self.base / "cache"
        self.make_book("Alpha")
        self.make_book("Beta")

    def make_book(self, name):
        book = self.shelf / name
        uid = "C01/S01/N01"
        self.write(
            book / "Probe_Content.md",
            "| 目编号 | TeX | 资料目录 |\n| --- | --- | --- |\n"
            f"| {uid} | first.tex | Materials/{uid} |\n",
        )
        self.write(
            book / "Materials/C01/S01/review.md",
            "| 目编号 | TeX | 标题 | 正文整理 | 来源对照 | 数学审核 | 证明回填 | 总结导引 | 疑点 | 结论 |\n"
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
            f"| {uid} | first.tex | 单位标题 | 未检查 | 未检查 | 未检查 | 未检查 | 未检查 | 无 | 未检查 |\n",
        )
        self.write(
            book / f"Materials/{uid}/record.md",
            f"# {uid}\n- TeX：first.tex\n- 来源PDF：样例.pdf\n",
        )
        self.write(book / f"Materials/{uid}/body.md", "正文资料\n")
        self.write(book / f"Materials/{uid}/proof.md", "证明资料\n")
        self.write(book / "first.tex", "\\subsection{单位标题}\n正文\n")
        self.write(
            book / "main.tex",
            "\\title{测试书}\n\\chapter{第一章}\n\\input{first}\n",
        )
        self.write(book / "Source.md", "# 合成来源\n")
        return book

    @staticmethod
    def write(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    def start(self, **kwargs):
        server = Server(self.root, port=0, **kwargs)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def request(self, server, route, data=None):
        request = Request(server.origin + route)
        if data is not None:
            request = Request(
                server.origin + route,
                json.dumps(data).encode("utf-8"),
                {
                    "Content-Type": "application/json",
                    "Origin": server.origin,
                    "X-Workbench-CSRF": server.token,
                },
            )
        try:
            response = urlopen(request, timeout=30)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.load(response)

    def normalized(self, data):
        result = json.loads(json.dumps(data))
        if isinstance(result, dict):
            result.pop("snapshot_at", None)
            result.pop("generated_at", None)
        return result

    def test_index_matches_live_navigation_and_catalog(self):
        live = self.start(use_index=False, index_cache=self.cache)
        cached = self.start(use_index=True, index_cache=self.cache)
        status, live_nav = self.request(live, "/navigation")
        self.assertEqual(status, 200)
        status, cached_nav = self.request(cached, "/navigation")
        self.assertEqual(status, 200)
        self.assertEqual(cached_nav, live_nav)
        status, live_data = self.request(live, "/data")
        self.assertEqual(status, 200)
        status, cached_data = self.request(cached, "/data")
        self.assertEqual(status, 200)
        self.assertEqual(
            self.normalized(cached_data), self.normalized(live_data)
        )
        self.assertFalse(live.index.enabled)
        self.assertEqual(live.index.builds, 0)
        self.assertEqual(cached.index.builds, 4)
        for book in ("Alpha", "Beta"):
            for kind in ("navigation", "data"):
                path = cached.index.cache_root / book / (kind + ".json")
                self.assertTrue(path.is_file(), path)
                wrapper = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(wrapper["schema"], 1)
                self.assertEqual(wrapper["kind"], kind)
                self.assertEqual(wrapper["book"], book)
                self.assertEqual(wrapper["root"], str(self.root.resolve()))
                self.assertEqual(len(wrapper["fingerprint"]), 64)

    def test_disk_cache_reused_and_corruption_rebuilds(self):
        first = self.start(use_index=True, index_cache=self.cache)
        self.assertEqual(self.request(first, "/navigation")[0], 200)
        self.assertEqual(self.request(first, "/data")[0], 200)
        self.assertEqual(first.index.builds, 4)
        _, nav = self.request(first, "/navigation")
        _, data = self.request(first, "/data")
        second = self.start(use_index=True, index_cache=self.cache)
        self.assertEqual(self.request(second, "/navigation")[0], 200)
        self.assertEqual(self.request(second, "/data")[0], 200)
        self.assertEqual(second.index.builds, 0)
        self.assertEqual(second.walk.walks, 1)
        _, nav2 = self.request(second, "/navigation")
        _, data2 = self.request(second, "/data")
        self.assertEqual(nav2, nav)
        self.assertEqual(self.normalized(data2), self.normalized(data))
        broken = second.index.cache_root / "Alpha" / "navigation.json"
        broken.write_text("not json", encoding="utf-8")
        third = self.start(use_index=True, index_cache=self.cache)
        self.assertEqual(self.request(third, "/navigation")[0], 200)
        self.assertEqual(third.index.builds, 1)
        repaired = json.loads(broken.read_text(encoding="utf-8"))
        self.assertEqual(repaired["kind"], "navigation")
        self.assertEqual(repaired["book"], "Alpha")

    def test_changed_book_rebuilds_only_itself(self):
        first = self.start(use_index=True, index_cache=self.cache)
        self.assertEqual(self.request(first, "/navigation")[0], 200)
        self.assertEqual(self.request(first, "/data")[0], 200)
        old_data = self.normalized(self.request(first, "/data")[1])
        self.write(
            self.shelf / "Alpha/first.tex",
            "\\subsection{新的单位标题}\n更新后的正文\n",
        )
        second = self.start(use_index=True, index_cache=self.cache)
        status, data = self.request(second, "/data")
        self.assertEqual(status, 200)
        self.assertEqual(second.index.builds, 1)
        new_data = self.normalized(data)
        by_name = {book["name"]: book for book in new_data["books"]}
        old_by_name = {book["name"]: book for book in old_data["books"]}
        self.assertNotEqual(
            by_name["Alpha"]["units"][0]["content_state"]["sha256"],
            old_by_name["Alpha"]["units"][0]["content_state"]["sha256"],
        )
        self.assertEqual(by_name["Beta"], old_by_name["Beta"])
        status, nav = self.request(second, "/navigation")
        self.assertEqual(status, 200)
        self.assertEqual(second.index.builds, 2)
        titles = {
            book["name"]: book["units"][0]["title"] for book in nav["books"]
        }
        self.assertEqual(titles, {"Alpha": "新的单位标题", "Beta": "单位标题"})

    def test_write_invalidates_cache_immediately(self):
        server = self.start(
            allow_write=True,
            write_books=["Alpha"],
            use_index=True,
            index_cache=self.cache,
        )
        status, nav = self.request(server, "/navigation")
        self.assertEqual(status, 200)
        alpha = next(book for book in nav["books"] if book["name"] == "Alpha")
        self.assertEqual(alpha["initialization"], "absent")
        status, data = self.request(server, "/data")
        self.assertEqual(status, 200)
        alpha = next(book for book in data["books"] if book["name"] == "Alpha")
        self.assertEqual(alpha["initialization"], "absent")
        aggregate_route = "/aggregate?" + urlencode({"book": "Alpha"})
        status, aggregate = self.request(server, aggregate_route)
        self.assertEqual(status, 200)
        self.assertFalse(aggregate["books"][0]["initialized"])
        search_route = "/search?" + urlencode(
            {"q": "正文", "book": "Alpha", "limit": "5"}
        )
        self.assertEqual(self.request(server, search_route)[0], 200)
        builds = server.index.builds
        status, result = self.request(
            server, "/init", {"book": "Alpha", "confirm": True}
        )
        self.assertEqual(status, 200, result)
        status, nav = self.request(server, "/navigation")
        self.assertEqual(status, 200)
        alpha = next(book for book in nav["books"] if book["name"] == "Alpha")
        self.assertEqual(alpha["initialization"], "ready")
        self.assertTrue(alpha["initialized"])
        self.assertEqual(server.index.builds, builds + 1)
        status, data = self.request(server, "/data")
        self.assertEqual(status, 200)
        alpha = next(book for book in data["books"] if book["name"] == "Alpha")
        self.assertEqual(alpha["initialization"], "ready")
        self.assertEqual(server.index.builds, builds + 2)
        status, aggregate = self.request(server, aggregate_route)
        self.assertEqual(status, 200)
        self.assertTrue(aggregate["books"][0]["initialized"])
        self.assertEqual(server.index.builds, builds + 3)
        self.assertEqual(self.request(server, search_route)[0], 200)
        self.assertEqual(server.index.builds, builds + 4)

    def test_unwritable_cache_falls_back(self):
        blocker = self.base / "cache-file"
        blocker.write_text("x", encoding="utf-8")
        first = self.start(use_index=True, index_cache=blocker)
        status, live = self.request(first, "/navigation")
        self.assertEqual(status, 200)
        status, data = self.request(first, "/data")
        self.assertEqual(status, 200)
        self.assertEqual(first.index.builds, 4)
        status, again = self.request(first, "/navigation")
        self.assertEqual(status, 200)
        self.assertEqual(again, live)
        self.assertEqual(first.index.builds, 4)
        self.assertFalse(data["audit_completed"] is False)

    def test_disabled_by_parameter_and_environment(self):
        disabled = self.start(use_index=False, index_cache=self.cache)
        status, nav = self.request(disabled, "/navigation")
        self.assertEqual(status, 200)
        status, data = self.request(disabled, "/data")
        self.assertEqual(status, 200)
        self.assertFalse(disabled.index.enabled)
        self.assertFalse(self.cache.exists())
        self.assertEqual(len(nav["books"]), 2)
        self.assertEqual(len(data["books"]), 2)
        with patch.dict(os.environ, {"LATEX_WORKBENCH_INDEX": "0"}):
            env_off = self.start(index_cache=self.cache)
            self.assertFalse(env_off.index.enabled)
            self.assertEqual(self.request(env_off, "/navigation")[0], 200)
            self.assertFalse(self.cache.exists())
        with patch.dict(os.environ, {"LATEX_WORKBENCH_INDEX": "1"}):
            env_on = self.start(index_cache=self.cache)
            self.assertTrue(env_on.index.enabled)
            self.assertEqual(self.request(env_on, "/navigation")[0], 200)
            self.assertTrue(self.cache.exists())

    def test_aggregate_and_search_cache_parity_and_files(self):
        live = self.start(use_index=False)
        cached = self.start(use_index=True, index_cache=self.cache)
        routes = [
            "/aggregate?" + urlencode({"book": "Alpha"}),
            "/aggregate?" + urlencode({"book": ""}),
            "/search?" + urlencode({"q": "正文", "book": "", "limit": "20"}),
            "/search?" + urlencode({"q": "正文", "book": "Alpha", "limit": "20"}),
        ]
        for route in routes:
            status_l, live_body = self.request(live, route)
            status_c, cached_body = self.request(cached, route)
            self.assertEqual(status_l, 200)
            self.assertEqual(status_c, 200)
            if route.startswith("/aggregate"):
                self.assertEqual(
                    self.normalized(cached_body), self.normalized(live_body)
                )
            else:
                self.assertEqual(cached_body, live_body)
        self.assertEqual(cached.index.builds, 4)
        for kind in ("aggregate", "search"):
            for book in ("Alpha", "Beta"):
                self.assertTrue(
                    (
                        cached.index.cache_root / book / (kind + ".json")
                    ).is_file()
                )

    def test_aggregate_and_search_rebuild_changed_book(self):
        first = self.start(use_index=True, index_cache=self.cache)
        self.assertEqual(
            self.request(first, "/aggregate?" + urlencode({"book": ""}))[0], 200
        )
        self.assertEqual(
            self.request(
                first,
                "/search?" + urlencode({"q": "正文", "book": "", "limit": "20"}),
            )[0],
            200,
        )
        self.assertEqual(first.index.builds, 4)
        self.write(
            self.shelf / "Beta/first.tex",
            "\\subsection{更新标题}\nNeedle Compact 内容\n",
        )
        second = self.start(use_index=True, index_cache=self.cache)
        status, found = self.request(
            second,
            "/search?" + urlencode({"q": "needle", "book": "", "limit": "20"}),
        )
        self.assertEqual(status, 200)
        self.assertEqual(second.index.builds, 1)
        self.assertEqual(found["total"], 1)
        self.assertEqual(found["results"][0]["book"], "Beta")
        self.assertIn("Needle Compact 内容", found["results"][0]["hits"][0]["text"])
        status, aggregate = self.request(
            second, "/aggregate?" + urlencode({"book": "Beta"})
        )
        self.assertEqual(status, 200)
        self.assertEqual(second.index.builds, 2)
        self.assertEqual(aggregate["books"][0]["book"], "Beta")
        self.assertEqual(
            self.request(second, "/aggregate?" + urlencode({"book": "Alpha"}))[0],
            200,
        )
        self.assertEqual(second.index.builds, 2)

    def test_readonly_zero_write_and_writable_persists(self):
        with patch("workbench_index.default_cache_dir", return_value=self.cache):
            readonly = self.start()
            self.assertTrue(readonly.index.enabled)
            self.assertFalse(readonly.index.persist)
            self.assertEqual(self.request(readonly, "/navigation")[0], 200)
            self.assertEqual(self.request(readonly, "/data")[0], 200)
            self.assertFalse(self.cache.exists())
            self.assertGreater(readonly.index.builds, 0)
            writable = self.start(allow_write=True, write_books=["Alpha"])
            self.assertTrue(writable.index.persist)
            self.assertEqual(self.request(writable, "/navigation")[0], 200)
            self.assertEqual(self.request(writable, "/data")[0], 200)
            self.assertTrue(self.cache.exists())

    def test_shared_walk_ttl_windows_and_invalidate(self):
        ticks = [10.0]
        walk = ShelfWalk(self.root, workbench_readonly.discover, clock=lambda: ticks[0])
        walk.snapshot(2.0)
        self.assertEqual(walk.walks, 1)
        ticks[0] = 11.0
        walk.snapshot(2.0)
        self.assertEqual(walk.walks, 1)
        ticks[0] = 12.5
        walk.snapshot(2.0)
        self.assertEqual(walk.walks, 2)
        ticks[0] = 12.6
        walk.snapshot(2.0, force=True)
        self.assertEqual(walk.walks, 3)
        walk.invalidate()
        ticks[0] = 12.7
        walk.snapshot(2.0)
        self.assertEqual(walk.walks, 4)
        server = self.start(use_index=True, index_cache=self.cache)
        self.assertEqual(self.request(server, "/navigation")[0], 200)
        self.assertEqual(server.walk.walks, 1)
        self.assertEqual(self.request(server, "/changes?since=%7B%7D")[0], 200)
        self.assertEqual(server.walk.walks, 1)
        other = self.start(use_index=True, index_cache=self.cache)
        self.assertEqual(self.request(other, "/changes?since=%7B%7D")[0], 200)
        self.assertEqual(other.walk.walks, 1)
        self.assertEqual(self.request(other, "/navigation")[0], 200)
        self.assertEqual(other.walk.walks, 1)

    def test_concurrent_navigation_single_flight(self):
        server = self.start(use_index=True, index_cache=self.cache)
        barrier = threading.Barrier(6)

        def call(_):
            barrier.wait(timeout=5)
            return self.request(server, "/navigation")

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(call, range(6)))
        for status, nav in results:
            self.assertEqual(status, 200)
            self.assertEqual(nav, results[0][1])
        self.assertEqual(server.index.builds, 2)
        self.assertEqual(server.walk.walks, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
