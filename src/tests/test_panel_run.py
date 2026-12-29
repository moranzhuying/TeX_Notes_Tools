"""面板回归测试二：真跑一个工具，并在它跑的过程中切走再切回。

    <venv>/Scripts/python.exe -X utf8 src/tests/test_panel_run.py

验证的是「切页保活」最关键的一条：面板从布局里摘下来之后，QProcess
还在跑，
输出落在被藏起来的面板里，卡片状态也会更新。以随包公开探针为子进程。
"""

import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_SRC = Path(__file__).resolve().parents[1]
if __name__ == "__main__" and sys.argv[1:2] == ["--fixture-clean"]:
    sys.path.insert(0, str(_SRC.parent / "tools" / "clean-aux"))
    import clean_aux

    clean_aux.WORKSPACE = Path(sys.argv.pop(2))
    sys.argv.pop(1)
    sys.exit(clean_aux.main())

sys.path.insert(0, str(_SRC))

import panel_config as panel_config  # noqa: E402

_test_root = _SRC.parent.parent / "tmp" / "build"
_test_root.mkdir(parents=True, exist_ok=True)
_test_dir = tempfile.TemporaryDirectory(prefix="panel-run-", dir=_test_root)
panel_config.CONFIG_PATH = Path(_test_dir.name) / "panel-config.json"

import panel_actions as actions  # noqa: E402
import panel_core as core  # noqa: E402
import panel_qt  # noqa: E402
from PySide6 import QtCore, QtWidgets  # noqa: E402

_fails = []


def _check(name, cond, detail=""):
    print(("PASS  " if cond else "FAIL  ") + name + ("  " + detail if detail else ""))
    if not cond:
        _fails.append(name)


_record = dict(
    area="测试",
    name="带 空格",
    branch="main",
    changed_count=None,
    ahead=None,
    behind=None,
    upstream=None,
    diagnostic="unreadable",
    last_fetch=None,
    issues=["文件 √ 缺失"],
    notes=["未配置上游"],
)
_payload = json.dumps({"repositories": [_record]})
_rows = actions._parse_status_rows(_payload)
_check(
    "保留空格和不可读状态",
    _rows[0][0] == "测试 / 带 空格" and "未完整" in actions._status_summary(_rows),
)
_check(
    "问题文字含对勾仍判有问题",
    "有问题" in actions._repo_summary(actions._parse_repo_rows(_payload)),
)
_check(
    "截断结果不报通过",
    not actions._parse_repo_rows(_payload[:-1])
    and "通过" not in actions._repo_summary([]),
)
_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
_win = panel_qt.MainWindow()
_win.show()

actions.SPECS["17"] = {
    **actions.SPECS["17"],
    "script": core.probe_path(),
    "build": lambda _v: [core.PROBE_ARGUMENT],
}
_win.open_panel("17")
_panel = _win._panels["17"]
_panel.run_btn.click()

# 刚起来就切走（相当于点「返回工具列表」）
_win.close_panel()
_check("切走后进程仍在跑", _panel.proc is not None)
_check("面板已被藏起", _panel.isHidden())

_deadline = time.time() + 90
while time.time() < _deadline and _panel.proc is not None:
    _app.processEvents()
    time.sleep(0.05)
_app.processEvents()

_check("任务已结束", _panel.proc is None)
_text = _panel._buffer
_check("输出落在被藏起的面板里", _text.strip() == core.PROBE_OUTPUT, repr(_text))
_check(
    "结果区有内容",
    _panel.out is not None and core.PROBE_OUTPUT in _panel.out.toPlainText(),
)
_check(
    "卡片状态已更新",
    "已完成" == _win.cards["17"].status.text(),
    f"status={_win.cards['17'].status.text()!r}",
)

_win.open_panel("17")
_check("切回来还是同一个面板", _win._panels["17"] is _panel)
_check("切回来输出还在", _panel._buffer == _text)
_check("切回来按钮已恢复", _panel.run_btn.isEnabled())

_panel.clear_result()
_check("清空后输出空", not _panel.out.toPlainText())

_panel.spec = {**_panel.spec, "build": lambda _v: ["无效参数"]}
_panel.run_btn.click()
_deadline = time.monotonic() + 10
while time.monotonic() < _deadline and _panel.proc is not None:
    _app.processEvents()
    time.sleep(0.05)
_check(
    "错误退出码与通过分开显示",
    _panel.proc is None and "执行失败（退出码 2）" == _panel.hint.text(),
)
_panel._append_output("x" * 250_010)
_check("长日志有上限和截断标志", len(_panel._buffer) == 250_000 and _panel._truncated)

_win.open_panel("8")
_clean = _win._panels["8"]
_root = Path(_test_dir.name).resolve()
_book = _root / "Learning/LaTeXNotes/临时 目录"
_book.mkdir(parents=True)
_paths = [_book / f"{i}.aux" for i in range(11)]
for path in _paths:
    path.write_bytes(b"fixture")
(_book / "main.fls").write_text(
    "".join(f"OUTPUT {item.name}\n" for item in _paths), encoding="utf-8", newline=""
)
_clean.spec = {
    **_clean.spec,
    "script": Path(__file__).resolve(),
    "build": lambda value: [
        "--fixture-clean",
        str(_root),
        *actions._build_clean_aux(value),
    ],
}
_clean.widgets["write"].setChecked(True)
_original = _clean._ask_approval


def _respond(files, repo):
    _check("清理列出完整绝对路径", files == list(map(str, _paths)) and not repo)
    QtCore.QTimer.singleShot(0, _click_dialog)
    return _original(files, repo)


def _click_dialog():
    dialog = _app.activeModalWidget()
    buttons = {item.text(): item for item in dialog.findChildren(QtWidgets.QPushButton)}
    _check("确认框默认取消", buttons["取消"].isDefault())
    if "公开发布" in buttons:
        entry = dialog.findChild(QtWidgets.QLineEdit)
        entry.setText("wrong/book")
        _check("目标不符不能公开", not buttons["公开发布"].isEnabled())
        entry.setText("example/book")
        buttons["公开发布"].click()
    else:
        buttons[_choice].click()


_clean._ask_approval = _respond
for _choice in ("取消", "移到备份"):
    _clean.run_btn.click()
    _deadline = time.monotonic() + 15
    while _clean.proc is not None and time.monotonic() < _deadline:
        _app.processEvents()
        time.sleep(0.01)
    _check("清理进程退出", _clean.proc is None, _clean.hint.text())
    if _choice == "取消":
        _check(
            "取消不误报完成",
            "取消" in _clean.hint.text() and all(item.exists() for item in _paths),
        )
    else:
        _check(
            "确认后移到备份",
            _clean.hint.text() == "已完成"
            and not any(item.exists() for item in _paths)
            and len(list((_root / ".workbuddy").rglob("*.aux"))) == 11,
        )
        _check("结果显示可恢复的批次目录", "产物备份：" in _clean.result_summary.text())

QtCore.QTimer.singleShot(0, _click_dialog)
_check(
    "公开确认返回完整目标", _original(["main.tex"], "example/book") == "example/book"
)

_pdf = dict(
    input="slides.pdf", outdir="", recursive=False, in_place=False, ccw=False, dry=False
)
for _opts in (_pdf, dict(_pdf, outdir="out", in_place=True)):
    try:
        actions._build_pdf_upright(_opts)
    except ValueError:
        _check("拒绝含糊的 PDF 写入方式", True)
    else:
        _check("拒绝含糊的 PDF 写入方式", False)
_check(
    "PDF 仅显式覆盖",
    actions._build_pdf_upright(dict(_pdf, in_place=True))
    == ["slides.pdf", "--in-place"],
)

_win.close()
print()
if _fails:
    print(f"失败 {len(_fails)} 项：{'、'.join(_fails)}")
    sys.exit(1)
print("全部通过")
