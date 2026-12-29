"""书架隔离、审核版本与关联判据的独立回归。"""

import json
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import workbench_launcher as launcher
from workbench_server import Server
from workbench_store import BookStore

_UNIT = "C01/S01/N01"
_ENTRY = (
    "| 目编号 | TeX | 资料目录 |\n|---|---|---|\n| "
    + _UNIT
    + " | first.tex | Materials/"
    + _UNIT
    + " |\n"
)
_REVIEW = (
    "| 目编号 | TeX | 正文整理 | 来源对照 | 数学审核 | 证明回填 | 疑点 | 结论 |\n"
    "|---|---|---|---|---|---|---|---|\n| "
    + _UNIT
    + " | first.tex | 未检查 | 未检查 | 未检查 | 未检查 | 无 | 无 |\n"
)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


class AuditRegressions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="workbench-audit-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.book = self.root / "Ready"
        self.record = self.book / f"Materials/{_UNIT}/record.md"
        self.review = self.book / "Materials/C01/S01/review.md"
        self.source = self.book / "first.tex"
        _write(self.record, f"# {_UNIT}\n- TeX：first.tex\n")
        _write(self.review, _REVIEW)
        _write(self.source, "\\subsection{正文标题}\n原文甲\n")
        _write(self.book / "Ready_Content.md", _ENTRY)

    def start(self, writable=False):
        server = Server(
            self.root, allow_write=writable, write_books=["Ready"] if writable else []
        )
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
                json.dumps({"book": "Ready", **data}).encode("utf-8"),
                {
                    "Content-Type": "application/json",
                    "Origin": server.origin,
                    "X-Workbench-CSRF": server.token,
                },
            )
        try:
            response = urlopen(request, timeout=10)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.load(response)

    def test_mixed_shelf_launcher_navigation_and_audit(self):
        _write(self.root / "Empty/Empty_Content.md", "# Empty：本地计划目录\n")
        _write(self.root / "Broken/Broken_Content.md", _ENTRY)
        _write(
            self.book / "main.tex",
            "\\title{示例书}\n\\input{preamble/layout}\n\\chapter{章标题}\n\\input{first}\n"
            "\\input{\\BodyPath/second.tex}\n",
        )
        components = (
            "page",
            "headings",
            "header-footer",
            "titling",
            "captions",
            "spacing",
        )
        _write(
            self.book / "preamble/layout.tex",
            "".join(f"\\input{{\\NoteLayoutPath/{name}.tex}}\n" for name in components),
        )
        self.assertEqual(launcher.root_path(str(self.root)), self.root.resolve())
        server = self.start()
        status, nav = self.request(server, "/navigation")
        self.assertEqual(status, 200)
        books = {book["name"]: book for book in nav["books"]}
        self.assertEqual(set(books), {"Empty", "Ready"})
        self.assertEqual(books["Empty"]["registration_status"], "empty")
        self.assertEqual(nav["conflicts"][0]["book"], "Broken")
        self.assertEqual(books["Ready"]["title"], "示例书")
        self.assertEqual(books["Ready"]["units"][0]["title"], "正文标题")
        diagnostics = books["Ready"]["title_diagnostics"]
        self.assertEqual(
            [(x["path"], x["line"]) for x in diagnostics[:6]],
            [("preamble/layout.tex", line) for line in range(1, 7)],
        )
        self.assertEqual(diagnostics[6]["target"], "\\BodyPath/second.tex")
        status, audit = self.request(server, "/data")
        self.assertEqual(status, 200)
        self.assertFalse(audit["audit_completed"])
        self.assertEqual(audit["book_errors"][0]["book"], "Broken")
        self.assertEqual(audit["summary"]["units"], 1)
        self.assertEqual(
            self.request(server, "/aggregate?book=")[1]["conflicts"][0]["book"],
            "Broken",
        )
        self.assertEqual(
            self.request(server, "/search?q=%E5%8E%9F%E6%96%87&book=&limit=10")[1][
                "total"
            ],
            1,
        )
        self.assertFalse((self.root / "Empty/Materials").exists())

    def test_review_and_summary_require_the_viewed_version(self):
        store = BookStore(self.root, "Ready")
        store.init()
        store.create_summaries()
        server = self.start(writable=True)
        routes = [
            (
                "/review?book=Ready&unit=" + _UNIT,
                "/patch-review",
                {"unit": _UNIT, "patch": {"body": "本轮完成", "conclusion": "完成"}},
            ),
            (
                "/summary?book=Ready&scope=C01",
                "/patch-summary",
                {"scope": "C01", "patch": {"summary": "本轮完成", "reason": "已核对"}},
            ),
        ]
        for index, (read_route, write_route, action) in enumerate(routes):
            with self.subTest(route=write_route):
                snapshot = self.request(server, read_route)[1]
                _write(self.source, f"\\subsection{{正文标题}}\n正文更新 {index}\n")
                self.assertEqual(
                    self.request(
                        server, write_route, {"expected": snapshot["sha256"], **action}
                    )[0],
                    400,
                )
                old = {
                    "expected": snapshot["sha256"],
                    "expected_basis": snapshot["basis_token"],
                    **action,
                }
                self.assertEqual(self.request(server, write_route, old)[0], 409)
                fresh = self.request(server, read_route)[1]
                self.assertEqual(fresh["sha256"], snapshot["sha256"])
                self.assertNotEqual(fresh["basis_token"], snapshot["basis_token"])
                old["expected_basis"] = fresh["basis_token"]
                self.assertEqual(self.request(server, write_route, old)[0], 200)
                self.assertEqual(self.request(server, write_route, old)[0], 409)
        summary = self.request(server, routes[1][0])[1]
        reason_only = {
            "scope": "C01",
            "patch": {"reason": "修改审核文字"},
            "expected": summary["sha256"],
            "expected_basis": summary["basis_token"],
        }
        self.assertEqual(self.request(server, "/patch-summary", reason_only)[0], 200)
        self.assertEqual(
            self.request(server, routes[1][0])[1]["basis_status"], "missing"
        )

    def test_review_rejects_stale_table_with_unchanged_basis(self):
        BookStore(self.root, "Ready").init()
        server = self.start(writable=True)
        route = "/review?book=Ready&unit=" + _UNIT
        snapshot = self.request(server, route)[1]
        external_edit = _REVIEW.replace(" | 无 | 无 |", " | 无 | 外部更新结论 |")
        _write(self.review, external_edit)
        fresh = self.request(server, route)[1]
        self.assertEqual(fresh["basis_token"], snapshot["basis_token"])
        self.assertNotEqual(fresh["sha256"], snapshot["sha256"])

        payload = {
            "unit": _UNIT,
            "expected": snapshot["sha256"],
            "expected_basis": snapshot["basis_token"],
            "patch": {"body": "进行中"},
        }
        self.assertEqual(self.request(server, "/patch-review", payload)[0], 409)
        self.assertEqual(self.review.read_bytes(), external_edit.encode("utf-8"))

        payload["expected"] = fresh["sha256"]
        self.assertEqual(self.request(server, "/patch-review", payload)[0], 200)
        row = self.request(server, route)[1]["row"]
        self.assertEqual(row["正文整理"], "进行中")
        self.assertEqual(row["结论"], "外部更新结论")

    def test_duplicate_outside_ancestor_and_request_index_reuse(self):
        store = BookStore(self.root, "Ready")
        store.init()
        baseline = store.read_review(_UNIT)
        _write(self.book / "Materials/C02/S01/review.md", _REVIEW)
        with self.assertRaisesRegex(ValueError, "缺失或重复"):
            store.patch_review(
                _UNIT, {"body": "进行中"}, baseline["sha256"], baseline["basis_token"]
            )
        server = self.start()
        data = self.request(server, "/navigation")[1]
        self.assertEqual(data["books"][0]["conflicts"][0]["count"], 2)
        self.assertEqual(
            self.request(server, "/review?book=Ready&unit=" + _UNIT)[0], 400
        )
        from workbench_features import aggregate_book

        reader = BookStore(self.root, "Ready", request_read=True)
        with patch.object(
            reader, "_review_index", wraps=reader._review_index
        ) as load_index:
            aggregate = aggregate_book(reader)
        self.assertEqual(load_index.call_count, 1)
        self.assertEqual(aggregate["conflicts"][0]["count"], 2)
        self.assertEqual(aggregate["stages"]["body"]["verified_done"], 0)

    def test_incomplete_initialization_requires_explicit_recovery(self):
        store = BookStore(self.root, "Ready")
        identity_path = self.book / "Materials/workbench/book.json"
        _write(
            identity_path,
            '{"schema_version":1,"book_id":"5d08bb66-ff7a-497a-a9a4-b744cdf86f47"}\n',
        )
        identity = identity_path.read_bytes()
        server = self.start(writable=True)
        data = self.request(server, "/navigation")[1]
        self.assertEqual(data["books"][0]["initialization"], "incomplete")
        self.assertEqual(
            self.request(server, "/runtime?book=Ready")[1]["initialization"],
            "incomplete",
        )
        self.assertFalse(store.path("Materials/workbench/runtime.json").exists())
        self.assertEqual(self.request(server, "/init", {"confirm": True})[0], 200)
        self.assertEqual(store.initialization(), "ready")
        self.assertEqual(identity_path.read_bytes(), identity)

    def test_incomplete_initialization_preserves_runtime_without_identity(self):
        store = BookStore(self.root, "Ready")
        identity_path = store.path("Materials/workbench/book.json")
        runtime_path = store.path("Materials/workbench/runtime.json")
        runtime = '{"schema_version":1,"book_id":"5d08bb66-ff7a-497a-a9a4-b744cdf86f47","revision":3}\n'
        _write(runtime_path, runtime)
        server = self.start(writable=True)

        self.assertEqual(
            self.request(server, "/navigation")[1]["books"][0]["initialization"],
            "incomplete",
        )
        self.assertEqual(
            self.request(server, "/runtime?book=Ready")[1]["initialization"],
            "incomplete",
        )
        self.assertFalse(identity_path.exists())
        status, error = self.request(server, "/init", {"confirm": True})
        self.assertEqual(status, 400)
        self.assertIn("身份文件缺失", error["error"])
        self.assertEqual(store.initialization(), "incomplete")
        self.assertFalse(identity_path.exists())
        self.assertEqual(runtime_path.read_bytes(), runtime.encode("utf-8"))

    def test_non_lf_review_readable_and_duplicate_summary_scoped(self):
        store = BookStore(self.root, "Ready")
        store.init()
        store.create_summaries()
        self.review.write_bytes(_REVIEW.replace("\n", "\r\n").encode("utf-8"))
        summary = store.path("Materials/workbench/summaries.md")
        with summary.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write("| C01 | 本轮完成 | 一处重复 |\n")
        review = store.read_review(_UNIT)
        self.assertFalse(review["writable_format"])
        with self.assertRaisesRegex(ValueError, "须为LF"):
            store.patch_review(
                _UNIT, {"body": "进行中"}, review["sha256"], review["basis_token"]
            )
        server = self.start()
        nav = self.request(server, "/navigation")[1]
        self.assertEqual(nav["books"][0]["conflicts"][0]["code"], "review_non_lf")
        stats = self.request(server, "/aggregate?book=Ready")[1]["books"][0]
        self.assertTrue(
            any(x["code"] == "summary_scope_duplicate" for x in stats["conflicts"])
        )
        self.assertEqual(stats["summary"]["chapter"]["verified_done"], 0)
        self.assertIn("C01/S01", stats["summary_scopes"])

    def test_browser_resumes_selected_book_and_filters_tasks_readonly(self):
        try:
            from playwright.sync_api import expect, sync_playwright
        except ModuleNotFoundError:
            self.skipTest("Playwright 未装在此解释器")
        _write(self.source, "\\subsection{正文标题}\n% TODO 当前第一本\n")
        other = self.root / "Second"
        shutil.copytree(self.book, other)
        uid = "C01/S01/N02"
        _write(
            other / "Ready_Content.md",
            _ENTRY + f"| {uid} | second.tex | Materials/{uid} |\n",
        )
        _write(other / f"Materials/{uid}/record.md", f"# {uid}\n- TeX：second.tex\n")
        _write(other / f"Materials/{uid}/proof.md", "# 隔离证明稿\n")
        _write(other / "second.tex", "\\subsection{第二单元}\n% TODO 当前需要定位\n")
        server = self.start()
        requests, errors = [], []
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="msedge", headless=True)
            context = browser.new_context(
                permissions=["clipboard-read", "clipboard-write"]
            )
            page = context.new_page()
            page.on("request", lambda request: requests.append(request.method))
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(server.origin)
            expect(page.locator("#activeTaskDetails")).to_contain_text("当前第一本")
            page.locator("#book").select_option("Second")
            page.locator("#unit").select_option(uid)
            expect(page.locator("#activeTaskDetails")).to_contain_text("当前需要定位")
            expect(page.locator("#activeTaskDetails")).to_contain_text("proof.md")
            expect(page.locator("#openActiveTex")).to_be_disabled()
            page.reload()
            expect(page.locator("#book")).to_have_value("Second")
            expect(page.locator("#unit")).to_have_value(uid)
            expect(page.locator("#activeTaskDetails")).to_contain_text("当前需要定位")
            page.get_by_text("问题汇总与分阶段统计 · 报告导出", exact=True).click()
            page.locator("#loadAllFeatures").click()
            expect(page.locator("#aggregateIssues")).to_contain_text("当前第一本")
            page.locator("#issueScope").select_option("unit")
            expect(page.locator("#aggregateIssues")).to_contain_text("当前需要定位")
            expect(page.locator("#aggregateIssues")).not_to_contain_text("当前第一本")
            page.locator("#copyHandoff").click()
            expect(page.locator("#message")).to_contain_text("交接草稿")
            content = page.evaluate("navigator.clipboard.readText()")
            self.assertIn("当前需要定位", content)
            self.assertIn("独立数学复核", content)
            browser.close()
        self.assertEqual(errors, [])
        self.assertNotIn("POST", requests)
        self.assertFalse(any(self.root.rglob("runtime.json")))


if __name__ == "__main__":
    unittest.main()
