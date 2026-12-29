"""真实八书只读浏览器验收；仅启动和停止本脚本拥有的随机端口服务。"""

import hashlib
import json
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

_WS = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(_WS / "WorkingTools/tools/progress"))
import workbench_readonly as workbench_readonly
import workbench_server as workbench_server

_out = Path(tempfile.mkdtemp(prefix="workbench_daily_browser_", dir=_WS / "outputs"))


def _hashes():
    return {
        str(item): hashlib.sha256(item.read_bytes()).hexdigest()
        for path in workbench_readonly.discover(_WS)
        for item in path.rglob("*")
        if item.is_file()
        and ".git" not in item.parts
        and item.suffix in {".tex", ".md", ".json", ".pdf"}
    }


_before = _hashes()
_server = workbench_server.Server(_WS / "Learning/LaTeXNotes", 0)
_text = threading.Thread(target=_server.serve_forever, daemon=True)
_text.start()
_result = {"errors": [], "checks": []}
try:
    with sync_playwright() as _pw:
        _browser = _pw.chromium.launch(channel="msedge", headless=True)
        try:
            _page = _browser.new_page(viewport={"width": 1500, "height": 1000})
            _page.on("pageerror", lambda error: _result["errors"].append(str(error)))
            _page.goto(_server.origin)
            _page.wait_for_function(
                "() => document.querySelector('#message').textContent.includes('轻量导航已读取')",
                timeout=60000,
            )
            _page.wait_for_function(
                "() => changeBaseline === true && Boolean(changeChecked) && document.querySelector('#freshness').textContent.includes('元数据扫描时间')",
                timeout=60000,
            )
            assert _page.locator("#book option").count() == 8
            assert _page.locator("#dailyRefresh").is_visible()
            assert _page.locator("#openTex").is_disabled()
            _result["checks"].append("真实八书导航/顶部显眼重读/默认拒绝打开")
            assert _page.locator("header #fullQuery").count() == 0
            assert _page.locator("#searchPanel #fullQuery").count() == 1
            assert _page.locator("#queryMirror").count() == 0
            _page.locator("#searchPanel").evaluate(
                "el => el.closest('details').open = true"
            )
            assert _page.locator("#fullQuery").is_visible()
            _page.locator("#fullQuery").fill("群")
            _page.locator("#bookSearch").click()
            _page.wait_for_selector(".source-line.current", timeout=60000)
            _page.wait_for_function(
                "() => document.querySelector('#hitParticipation').textContent.includes('PDF时间')",
                timeout=60000,
            )
            assert _page.locator("#hitOpenTex").is_disabled()
            _result["checks"].append(
                "真实搜索命中源码/保守输入链/PDF时间/命中打开默认拒绝"
            )
            _page.screenshot(path=str(_out / "daily.png"), full_page=True)
            _page.locator("#dailyRefresh").click()
            _page.wait_for_function(
                "() => document.querySelector('#message').textContent.includes('手动重新读取')",
                timeout=60000,
            )
            _result["checks"].append("真实只读手动重读")
            assert not _result["errors"]
        finally:
            _browser.close()
finally:
    _server.shutdown()
    _text.join(10)
    _server.server_close()
_result["real_hash_unchanged"] = _before == _hashes()
assert _result["real_hash_unchanged"]
_result["hash_count"] = len(_before)
(_out / "evidence.json").write_text(
    json.dumps(_result, ensure_ascii=False, indent=2), encoding="utf-8"
)
print(json.dumps({"out": str(_out), **_result}, ensure_ascii=False))
