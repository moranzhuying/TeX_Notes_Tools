"""面板回归测试一：单实例、切页保活、列宽、清空。

离屏运行，不弹窗口，也不碰真实配置（配置写到临时目录）：

    <venv>/Scripts/python.exe -X utf8 src/tests/test_panel_ui.py

覆盖的四条都是 2026-11-15 那轮改动：
1. 命名互斥体只放行一个实例；
2. 「返回工具列表」再回来，表单值 / 结果 / 进程都还在；
3. 默认列宽按内容算、末列补足，用户拖过之后刷新不重置；
4. 「清空」清掉结果但不打断任务。
"""

import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_SRC))

import panel_config as panel_config  # noqa: E402

# 配置与 PID 都落在独立测试目录。
_test_root = _SRC.parent.parent / "tmp" / "build"
_test_root.mkdir(parents=True, exist_ok=True)
_test_dir = tempfile.TemporaryDirectory(prefix="panel-test-", dir=_test_root)
panel_config.CONFIG_PATH = Path(_test_dir.name) / "settings" / "panel-config.json"

import panel_actions  # noqa: E402
import panel_qt  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

_fails = []


def _check(name, cond, detail=""):
    print(("PASS  " if cond else "FAIL  ") + name + ("  " + detail if detail else ""))
    if not cond:
        _fails.append(name)


_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

# 1. 单实例
if os.name == "nt":
    panel_qt.MUTEX_NAME += f"-test-{os.getpid()}"
    os.environ.pop("PANEL_ALLOW_MULTI", None)
    _first = panel_qt._claim_single_instance()
    _second = panel_qt._claim_single_instance()
    _check("单实例：第一次拿到锁", _first is True)
    _check("单实例：第二次被拒", _second is False)

# 2~4. 主窗口
_win = panel_qt.MainWindow()
_win.show()

_tool = next(text for text in _win.tools if text["id"] == "16")
_win.open_panel("16")
_panel = _win._panels.get("16")
_check("打开工具页并建了面板", _panel is not None)

_panel.widgets["interval"].setText("37")
_panel._show_result(
    "[2026-11-15 18:30:00][123][INFO] 启动 第一次运行\n"
    "[2026-11-15 18:30:05][123][INFO] 提交完成 3 个文件\n"
)
_rows_before = _panel.table.rowCount()
_check("结果表有行", _rows_before > 0, f"行数={_rows_before}")

_widths = [
    _panel.table.horizontalHeader().sectionSize(index)
    for index in range(_panel.table.columnCount())
]
_check("默认列宽不小于 110", min(_widths) >= 110, f"宽度={_widths}")
_check("首列放得下时间", _widths[0] >= 130, f"首列={_widths[0]}")

_win.close_panel()
_check("返回列表后面板仍被持有", _win._panels.get("16") is _panel)
_check("面板已从布局摘下且隐藏", _panel.isHidden())
_win.open_panel("16")
_check("回到同一页时复用同一个面板", _win._panels.get("16") is _panel)
_check(
    "表单值还在",
    _panel.widgets["interval"].text() == "37",
    f"interval={_panel.widgets['interval'].text()!r}",
)
_check("结果还在", _panel.table.rowCount() == _rows_before and _rows_before > 0)

_header = _panel.table.horizontalHeader()
_header.resizeSection(0, 260)  # 等价于用户拖到 260，会发 sectionResized
with patch.object(
    panel_config, "CONFIG_PATH", panel_config.CONFIG_PATH.with_name("first-run.json")
), patch.object(
    Path, "replace", side_effect=PermissionError("fixture config write failure")
):
    _panel._save_column_widths()
    _check("首次列宽保存失败有反馈", "列宽保存失败" in _panel.hint.text())
    _check(
        "首次列宽保存失败后仍用空默认值",
        not panel_config.CONFIG_PATH.exists()
        and panel_config.load()["column_widths"] == {},
    )
_panel._save_column_widths()
_check(
    "拖动后内存里的宽度已更新",
    _panel._saved_widths[0] == 260,
    f"_saved_widths={_panel._saved_widths}",
)
_panel._show_result("[2026-11-15 18:31:00][123][INFO] 第二次运行\n")
_check(
    "再次刷新不重置列宽",
    _header.sectionSize(0) == 260,
    f"首列={_header.sectionSize(0)}",
)

_stored = (panel_config.load().get("column_widths") or {}).get("16")
_check("宽度落盘", _stored is not None and _stored[0] == 260, f"stored={_stored}")
_settings = _win.settings_page
_settings.theme_combo.setCurrentIndex(_settings.theme_combo.findData("light"))
_check(
    "交替保存主题保留列宽",
    panel_config.load().get("column_widths", {}).get("16") == _stored,
)
_header.resizeSection(0, 280)
_panel._save_column_widths()
_check(
    "再次保存列宽保留主题",
    panel_config.load()["theme"] == "light"
    and panel_config.load()["column_widths"]["16"][0] == 280,
)
_before = panel_config.CONFIG_PATH.read_bytes()
with patch.object(
    Path, "replace", side_effect=PermissionError("fixture config write failure")
), patch.object(_win, "toast") as toast:
    _settings.theme_combo.setCurrentIndex(_settings.theme_combo.findData("dark"))
    _check(
        "主题保存失败有反馈", toast.called and "设置保存失败" in toast.call_args.args[0]
    )
    _check("主题保存失败保留旧文件", panel_config.CONFIG_PATH.read_bytes() == _before)
    _panel.reset_column_widths()
    _check("恢复默认列宽保存失败有反馈", "列宽设置保存失败" in _panel.hint.text())
    _check(
        "恢复默认列宽保存失败保留旧文件",
        panel_config.CONFIG_PATH.read_bytes() == _before,
    )

_panel.reset_column_widths()
_check("恢复默认后不再记忆", _panel._saved_widths is None)
_check(
    "恢复默认后宽度回落",
    _header.sectionSize(0) != 280,
    f"首列={_header.sectionSize(0)}",
)

_panel.clear_result()
_check("清空后表格没有行", _panel.table.rowCount() == 0)
_check("清空后缓冲已丢", _panel._buffer == "")

_header.resizeSection(1, 300)
_panel._save_column_widths()
_rebuilt = panel_actions.build("16", _tool)
_width = _rebuilt.table.horizontalHeader().sectionSize(1)
_check("重建后按记忆恢复列宽", _width == 300, f"第 2 列={_width}")

_check(
    "每项菜单都有 Qt 表单",
    all(panel_actions.has_form(item["id"]) for item in _win.tools),
)
_win.open_panel("4")
_workbench = _win._panels["4"]
_data = _workbench.values()
_check("Qt 工作台不显示写入许可", "allow_write" not in _data and "books" not in _data)
_data.update(allow_write=True, books="Example", allow_open=True)
_args = _workbench.spec["build"](_data)
_check(
    "只转发独立的 TeXstudio 打开许可",
    "--allow-open" in _args
    and "--allow-write" not in _args
    and "--write-book" not in _args,
)

workspace = SimpleNamespace(
    snapshot=lambda: {"workspace": "fixture"},
    render=lambda: "<h1>工作区总览</h1>",
    search=lambda *args: {"filters": args},
)
with patch.dict(sys.modules, {"workspace_view": workspace}), patch(
    "webbrowser.open", return_value=True
) as _launch:
    _win.open_workspace()
    _url = _launch.call_args.args[0]
    _check("Qt 优先打开同源总览", urlsplit(_url).path == "/workspace")
    with urlopen(_url, timeout=5) as _response:
        _check("总览返回 UTF-8 页面", "工作区总览" in _response.read().decode("utf-8"))
    with urlopen(_url + ".json", timeout=5) as _response:
        _check("总览 JSON 返回快照", json.load(_response) == {"workspace": "fixture"})
    with urlopen(
        _url + ".json?" + urlencode({"q": "术语", "book": "书"}), timeout=5
    ) as _response:
        _check(
            "总览 JSON 传递查询和默认参数",
            json.load(_response) == {"filters": ["术语", "", "书"]},
        )
    try:
        urlopen(_url.removesuffix("/workspace") + "/api/state", timeout=5).close()
    except HTTPError as exc:
        _check("Qt 总览服务器只开放总览路由", exc.code == 404)
    else:
        _check("Qt 总览服务器只开放总览路由", False)

_win.close()

print()
if _fails:
    print(f"失败 {len(_fails)} 项：{'、'.join(_fails)}")
    sys.exit(1)
print("全部通过")
