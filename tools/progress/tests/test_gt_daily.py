"""以合成 GT 书架验收许可及 HTTP 保存。"""

import hashlib
import http.client
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import workbench_launcher as workbench_launcher
import workbench_store as workbench_store


class GTTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory(prefix="gt_daily_")
        cls.addClassCleanup(temporary.cleanup)
        cls.evidence = Path(temporary.name)
        cls.uid = "C05/S02/N01"
        cls.source = cls.evidence / "fixture"
        files = {
            "GT_Content.md": f"| 目编号 | TeX | 资料目录 |\n|---|---|---|\n| {cls.uid} | unit.tex | Materials/{cls.uid} |\n",
            "Materials/C05/S02/review.md": "| 目编号 | TeX | 正文整理 | 来源对照 | 数学审核 | 证明回填 | 疑点 | 结论 |\n"
            f"|---|---|---|---|---|---|---|---|\n| {cls.uid} | unit.tex | 未检查 | 未检查 | 未检查 | 未检查 | 无 | 未检查 |\n",
            f"Materials/{cls.uid}/record.md": f"# {cls.uid}\n- TeX：unit.tex\n",
            "Source.md": "# 隔离来源\n",
            "unit.tex": "\\subsection{隔离正文}\n",
        }
        for name, text in files.items():
            target = cls.source / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8", newline="\n")

    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="case_", dir=self.evidence))
        self.root = self.base / "shelf"
        shutil.copytree(self.source, self.root / "General_Topology")
        self.store = workbench_store.BookStore(self.root, "General_Topology")
        self.store.init()
        self.store.create_summaries()
        self.config = self.base / "local.json"
        self.data = workbench_launcher.defaults() | {"root": str(self.root), "port": 0}
        self.data["port"] = 7656
        self.identity = self.store.identity()["book_id"]
        self.granted = workbench_launcher.grant_gt(
            self.data, self.identity, self.config
        )
        self.session = workbench_launcher.Session()
        self.addCleanup(self.session.stop)

    def start(self, data):
        # 服务允许随机隔离端口，配置校验仍验证有效真实端口。
        import socket

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.session.start(data | {"port": port}, self.config, True)

    def request(self, path, data=None):
        server = self.session.server
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=20)
        headers = {
            "Origin": server.origin,
            "X-Workbench-CSRF": server.token,
            "Content-Type": "application/json",
        }
        conn.request(
            "POST" if data is not None else "GET",
            path,
            None if data is None else json.dumps(data),
            headers,
        )
        response = conn.getresponse()
        result = response.status, json.loads(response.read())
        conn.close()
        return result

    def test_default_readonly(self):
        self.start(self.data)
        self.assertFalse(self.session.server.allow_write)
        self.assertEqual(
            self.request("/init", {"book": "General_Topology", "confirm": True})[0], 403
        )

    def test_root_identity_and_same_name(self):
        self.assertEqual(
            workbench_launcher.write_permission(self.granted, self.config),
            (True, ("General_Topology",)),
        )
        external = self.base / "external"
        shutil.copytree(self.root, external)
        with self.assertRaises(ValueError):
            workbench_launcher.write_permission(
                self.granted | {"root": str(external)}, self.config
            )
        with self.assertRaises(ValueError):
            workbench_launcher.grant_gt(self.data, "错误ID", self.config)
        changed = workbench_launcher.change_root(
            self.granted, str(external), self.config
        )
        self.assertEqual(changed["write_books"], [])
        self.assertEqual(changed["write_root"], "")
        self.assertFalse(changed["allow_write"])
        with self.assertRaises(ValueError):
            workbench_launcher.write_permission(
                self.granted | {"write_books": ["Algebra"]}, self.config
            )

    def test_independent_open_and_panel_confirmation(self):
        import contextlib
        import io
        from unittest.mock import patch

        workbench_launcher.save_config(self.data, self.config)
        with patch.object(
            sys, "stdin", io.StringIO("7\n" + self.identity + "\nn\n0\n")
        ), contextlib.redirect_stdout(io.StringIO()):
            workbench_launcher.panel(self.config, True)
        self.assertFalse(workbench_launcher.load_config(self.config)["allow_write"])
        with patch.object(
            sys, "stdin", io.StringIO("7\n" + self.identity + "\nGT\n0\n")
        ), contextlib.redirect_stdout(io.StringIO()):
            workbench_launcher.panel(self.config, True)
        self.assertTrue(workbench_launcher.load_config(self.config)["allow_write"])
        self.assertFalse(workbench_launcher.load_config(self.config)["allow_open"])
        self.start(self.granted | {"allow_open": True})
        self.assertTrue(self.session.server.allow_open)
        self.assertTrue(self.session.server.allow_write)

    def test_gt_runtime_review_summary_conflicts(self):
        self.start(self.granted)
        status, runtime = self.request("/runtime?book=General_Topology")
        self.assertEqual(status, 200)
        payload = {
            "book": "General_Topology",
            "expected": runtime["sha256"],
            "revision": runtime["data"]["revision"],
            "patch": {"plan": [self.uid]},
        }
        self.assertEqual(self.request("/patch-runtime", payload)[0], 200)
        self.assertEqual(self.request("/patch-runtime", payload)[0], 409)
        status, review = self.request("/review?book=General_Topology&unit=" + self.uid)
        payload = {
            "book": "General_Topology",
            "unit": self.uid,
            "expected": review["sha256"],
            "expected_basis": review["basis_token"],
            "patch": {"body": "进行中"},
        }
        self.assertEqual(self.request("/patch-review", payload)[0], 200)
        self.assertEqual(self.request("/patch-review", payload)[0], 409)
        status, summary = self.request("/summary?book=General_Topology&scope=C05")
        payload = {
            "book": "General_Topology",
            "scope": "C05",
            "expected": summary["sha256"],
            "expected_basis": summary["basis_token"],
            "patch": {"summary": "进行中", "reason": "隔离验收"},
        }
        self.assertEqual(self.request("/patch-summary", payload)[0], 200)
        self.assertEqual(self.request("/patch-summary", payload)[0], 409)
        identity = self.root / "General_Topology/Materials/workbench/book.json"
        identity.write_text('{"book_id":"替换ID"}', encoding="utf-8")
        self.assertEqual(self.request("/patch-summary", payload)[0], 403)

    def test_seven_books_denied_without_initializing(self):
        names = [
            "Algebra",
            "Integral_Theory",
            "Topological_Vector_Space",
            "Functions_of_a_Real_Variable",
            "Spectral_Theory",
            "Algebraic_Topology",
            "Differential_and_Analytic_Manifolds",
        ]
        for name in names:
            shutil.copytree(self.source, self.root / name)
        before = {
            str(page): hashlib.sha256(page.read_bytes()).hexdigest()
            for item in names
            for page in (self.root / item).rglob("*")
            if page.is_file()
        }
        self.start(self.granted)
        for name in names:
            with self.subTest(book=name):
                for path, extra in [
                    ("/init", {"confirm": True}),
                    (
                        "/patch-runtime",
                        {"expected": "0" * 64, "revision": 0, "patch": {"plan": []}},
                    ),
                    (
                        "/patch-review",
                        {
                            "unit": self.uid,
                            "expected": "0" * 64,
                            "patch": {"body": "进行中"},
                        },
                    ),
                    ("/create-summaries", {"confirm": True}),
                    (
                        "/restore",
                        {
                            "backup_id": "隔离不存在",
                            "expected": "0" * 64,
                            "confirm": True,
                        },
                    ),
                    (
                        "/patch-summary",
                        {
                            "scope": "C05",
                            "expected": "0" * 64,
                            "patch": {"summary": "进行中"},
                        },
                    ),
                ]:
                    self.assertEqual(self.request(path, {"book": name} | extra)[0], 403)
                self.assertFalse((self.root / name / "Materials/workbench").exists())
        after = {
            str(page): hashlib.sha256(page.read_bytes()).hexdigest()
            for item in names
            for page in (self.root / item).rglob("*")
            if page.is_file()
        }
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main(verbosity=2)
