"""真实Edge页面到隔离HTTP的搜索旧命中拒绝验收。"""

import hashlib
import json
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import sync_playwright

_WS = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(_WS / "WorkingTools/tools/progress"))
import workbench_pdf as workbench_pdf
import workbench_server as workbench_server

_out = Path(
    tempfile.mkdtemp(
        prefix="line_browser_", dir=_WS / "outputs/workbench_line_verify_20261013"
    )
)
_root = _out / "shelf"
_book = _root / "Book"
(_book / "Materials/C1/N1").mkdir(parents=True)
_target = _book / "中文 空格 & [合法] #定位.tex"
_original = "".join(f"% marker 行{i}\n" for i in range(1, 41)).encode("utf-8")
_target.write_bytes(_original)
(_book / "Probe_Content.md").write_text(
    "| 目编号 | TeX | 资料目录 |\n|---|---|---|\n| C1/N1 | "
    + _target.name
    + " | Materials/C1/N1 |\n",
    encoding="utf-8",
    newline="\n",
)
(_book / "main.tex").write_text(
    "\\input{" + _target.name + "}\n", encoding="utf-8", newline="\n"
)
(_book / "Materials/review.md").write_text(
    "| 目编号 | 标题 | TeX | 正文整理 | 来源对照 | 数学审核 | 证明回填 | 总结导引 | 疑点 | 结论 |\n|---|---|---|---|---|---|---|---|---|---|\n| C1/N1 | 临时单位 | "
    + _target.name
    + " | 未检查 | 未检查 | 未检查 | 未检查 | 未检查 | 无 | |\n",
    encoding="utf-8",
    newline="\n",
)
_server = workbench_server.Server(_root, allow_open=True)
_text = threading.Thread(target=_server.serve_forever, daemon=True)
_text.start()
_result = {"checks": [], "errors": [], "responses": []}
try:
    with patch.object(
        workbench_pdf, "executable", return_value="mock.exe"
    ), patch.object(
        workbench_pdf.subprocess, "Popen"
    ) as _spawn, sync_playwright() as _pw:
        _browser = _pw.chromium.launch(channel="msedge", headless=True)
        try:
            _page = _browser.new_page(viewport={"width": 1400, "height": 1000})
            _page.on("pageerror", lambda error: _result["errors"].append(str(error)))
            _page.on("dialog", lambda data: data.accept())
            _page.goto(_server.origin)
            _page.wait_for_function(
                "() => document.querySelector('#message').textContent.includes('轻量导航已读取') || document.querySelector('#message').textContent.includes('启动读取失败')"
            )
            assert (
                "启动读取失败" not in _page.locator("#message").inner_text()
            ), _page.locator("#message").inner_text()
            _page.locator("#searchPanel").evaluate(
                "el => el.closest('details').open=true"
            )
            for _kind, _raw in [
                ("新增", b"% new\n" + _original),
                ("删除", _original.split(b"\n", 1)[1]),
                ("等长替换", _original.replace(b"marker", b"xxxxxx", 1)),
            ]:
                _target.write_bytes(_original)
                _page.locator("#fullQuery").fill("marker")
                _page.locator("#bookSearch").click()
                _page.wait_for_selector(".source-line.current")
                _page.wait_for_function(
                    "() => selectedHit !== null && !document.querySelector('#hitOpenTex').disabled"
                )
                _hit = _page.evaluate("selectedHit")
                assert _hit["sha256"] == hashlib.sha256(_original).hexdigest()
                _target.write_bytes(_raw)
                with _page.expect_response(
                    lambda record: record.url.endswith("/open")
                ) as _response:
                    _page.locator("#hitOpenTex").click()
                _value = _response.value
                _payload = _value.request.post_data_json
                _body = _value.json()
                assert _value.status == 409, _body
                assert _payload["expected"] == _hit["sha256"]
                assert "已变化" in _body["error"]
                _page.wait_for_function(
                    "() => document.querySelector('#message').textContent.includes('已变化')"
                )
                _spawn.assert_not_called()
                _result["checks"].append(_kind + "：真实浏览器POST到HTTP409且零spawn")
                _result["responses"].append(
                    {
                        "kind": _kind,
                        "status": _value.status,
                        "request": _payload,
                        "response": _body,
                    }
                )
                _page.screenshot(path=str(_out / (_kind + ".png")), full_page=True)
            _target.write_bytes(_original)
            _page.locator("#bookSearch").click()
            _page.wait_for_selector(".source-line.current")
            with _page.expect_response(
                lambda record: record.url.endswith("/open")
            ) as _response:
                _page.locator("#hitOpenTex").click()
            assert _response.value.status == 200
            assert _spawn.call_count == 1
            assert _spawn.call_args.args[0][-3:] == ["--line", "1", str(_target)]
            _result["checks"].append("新搜索正常打开200及完整特殊路径参数")
            assert not _result["errors"]
        finally:
            _browser.close()
finally:
    _server.shutdown()
    _text.join(10)
    _server.server_close()
(_out / "evidence.json").write_text(
    json.dumps(_result, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n"
)
print(json.dumps({"out": str(_out), **_result}, ensure_ascii=False))
