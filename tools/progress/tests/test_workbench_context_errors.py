"""Read-only feedback checks for missing sources, inactive chapters, and failed previews."""
import http.client
import json
from pathlib import Path
import sys
from threading import Thread
from unittest.mock import patch
import unittest

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))

import workbench_context
import workbench_server

ROOT = Path(__file__).resolve().parents[4]
UNIT = "C01/S01/N01"


class ContextFeedbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = workbench_server.Server(ROOT, port=0)
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def request(self, method, path, payload=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=15)
        headers = {"Origin": self.server.origin}
        body = None
        if payload is not None:
            headers.update({
                "Content-Type": "application/json",
                "X-Workbench-CSRF": self.server.token,
            })
            body = json.dumps(payload, ensure_ascii=False)
        conn.request(method, path, body=body, headers=headers)
        response = conn.getresponse()
        result = response.status, json.loads(response.read().decode("utf-8"))
        conn.close()
        return result

    def test_missing_original_and_page_mapping_are_explicit(self):
        book = "Algebra"
        route = f"/unit-context?book={book}&unit={UNIT}"
        pdf_route = f"/original-pdf?book={book}&unit={UNIT}"

        with patch.object(workbench_context.materials, "field", side_effect=lambda _p, key: "" if key == "来源PDF" else "1"):
            status, context = self.request("GET", route)
            self.assertEqual(status, 200)
            self.assertFalse(context["source"]["available"])
            status, error = self.request("GET", pdf_route)
            self.assertEqual(status, 400)
            self.assertIn("原书或页码未登记", error["error"])

        with patch.object(
            workbench_context.materials,
            "field",
            side_effect=lambda _p, key: "英译本/代数_第1章~第3章_英文版_N. Bourbaki.pdf" if key == "来源PDF" else "未检查",
        ), patch.object(workbench_context.materials, "parse_span", return_value=(None, None)):
            status, context = self.request("GET", route)
            self.assertEqual(status, 200)
            self.assertFalse(context["source"]["available"])
            status, error = self.request("GET", pdf_route)
            self.assertEqual(status, 400)
            self.assertIn("原书或页码未登记", error["error"])

    def test_unenabled_chapter_reports_inactive_entry(self):
        # Keep the fixture inactive even when the real book enables every chapter.
        parse_main = workbench_context.chapter.parse_main
        inactive = r"""
\begin{document}
\mainmatter
%\chapter{Flat Modules}
%\input{./Content/1_Flat_Modules/index}
\backmatter
\end{document}
"""
        self.enterContext(patch.object(
            workbench_context.chapter, "parse_main", side_effect=lambda _: parse_main(inactive)
        ))
        status, context = self.request(
            "GET", "/unit-context?book=Commutative_Algebra&unit=C01/S01/N01"
        )
        self.assertEqual(status, 200)
        self.assertIsNone(context["chapter"])
        self.assertIn("没有唯一匹配的活动章入口", context["reason"])

        status, error = self.request("POST", "/chapter-preview", {
            "book": "Commutative_Algebra",
            "unit": "C01/S01/N01",
            "confirm": True,
            "basis": context["basis"],
        })
        self.assertEqual(status, 400)
        self.assertIn("没有唯一匹配的活动章入口", error["error"])

    def test_build_failure_preserves_status_and_errors(self):
        info = {"basis": "isolated-basis", "tex": "Content/unit.tex"}
        with patch.object(workbench_context, "resolve", return_value=(info, [], {"dir": "Chapter"})), \
                patch.object(workbench_context.daily, "participation", return_value={"static_chain_seen": True}), \
                patch.object(workbench_context.chapter, "build", return_value={
                    "status": "failed", "errors": ["synthetic XeLaTeX failure"],
                }):
            status, result = self.request("POST", "/chapter-preview", {
                "book": "Algebra",
                "unit": UNIT,
                "confirm": True,
                "basis": info["basis"],
            })
        self.assertEqual(status, 200)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["errors"], ["synthetic XeLaTeX failure"])
        self.assertTrue(result["chain_seen"])
        self.assertNotIn("preview", result)


if __name__ == "__main__":
    unittest.main()
