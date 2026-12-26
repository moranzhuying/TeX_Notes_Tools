# -*- coding: utf-8 -*-
"""面板回归测试二：真跑一个工具，并在它跑的过程中切走再切回。

    <venv>/Scripts/python.exe -X utf8 src/tests/test_panel_run.py

验证的是「切页保活」最关键的一条：面板从布局里摘下来之后，QProcess 还在跑，
输出落在被藏起来的面板里，卡片状态也会更新。以随包公开探针为子进程。
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

SRC = Path(__file__).resolve().parents[1]
if __name__ == "__main__" and sys.argv[1:2] == ["--fixture-clean"]:
    sys.path.insert(0, str(SRC.parent / "tools" / "clean_aux"))
    import clean_aux
    clean_aux.WORKSPACE = Path(sys.argv.pop(2))
    sys.argv.pop(1)
    sys.exit(clean_aux.main())

sys.path.insert(0, str(SRC))

import panel_config as cfg  # noqa: E402

test_root = SRC.parent.parent / "tmp" / "build"
test_root.mkdir(parents=True, exist_ok=True)
test_dir = tempfile.TemporaryDirectory(prefix="panel-run-", dir=test_root)
cfg.CONFIG_PATH = Path(test_dir.name) / "panel-config.json"

import panel_qt  # noqa: E402
import panel_actions as actions  # noqa: E402
import panel_core as core  # noqa: E402
from PySide6 import QtCore, QtWidgets  # noqa: E402

fails = []


def check(name, cond, detail=""):
    print(("PASS  " if cond else "FAIL  ") + name + ("  " + detail if detail else ""))
    if not cond:
        fails.append(name)


record = dict(area="测试", name="带 空格", branch="main", changed_count=None,
              ahead=None, behind=None, upstream=None, diagnostic="unreadable",
              last_fetch=None, issues=["文件 ✓ 缺失"], notes=["未配置上游"])
payload = json.dumps({"repositories": [record]})
rows = actions._parse_status_rows(payload)
check("保留空格和不可读状态", rows[0][0] == "测试 / 带 空格" and
      "未完整" in actions._status_summary(rows))
check("问题文字含对勾仍判有问题", "有问题" in actions._repo_summary(actions._parse_repo_rows(payload)))
check("截断结果不报通过", not actions._parse_repo_rows(payload[:-1]) and
      "通过" not in actions._repo_summary([]))
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
win = panel_qt.MainWindow()
win.show()

actions.SPECS["17"] = {**actions.SPECS["17"], "script": core.probe_path(),
                       "build": lambda _v: [core.PROBE_ARGUMENT]}
win.open_panel("17")
panel = win._panels["17"]
panel.run_btn.click()

# 刚起来就切走（相当于点「返回工具列表」）
win.close_panel()
check("切走后进程仍在跑", panel.proc is not None)
check("面板已被藏起", panel.isHidden())

deadline = time.time() + 90
while time.time() < deadline and panel.proc is not None:
    app.processEvents()
    time.sleep(0.05)
app.processEvents()

check("任务已结束", panel.proc is None)
text = panel._buffer
check("输出落在被藏起的面板里", text.strip() == core.PROBE_OUTPUT, repr(text))
check("结果区有内容",
      panel.out is not None and core.PROBE_OUTPUT in panel.out.toPlainText())
check("卡片状态已更新", "已完成" == win.cards["17"].status.text(),
      "status={!r}".format(win.cards["17"].status.text()))

win.open_panel("17")
check("切回来还是同一个面板", win._panels["17"] is panel)
check("切回来输出还在", panel._buffer == text)
check("切回来按钮已恢复", panel.run_btn.isEnabled())

panel.clear_result()
check("清空后输出空", not panel.out.toPlainText())

panel.spec = {**panel.spec, "build": lambda _v: ["无效参数"]}
panel.run_btn.click()
deadline = time.monotonic() + 10
while time.monotonic() < deadline and panel.proc is not None:
    app.processEvents()
    time.sleep(0.05)
check("错误退出码与通过分开显示", panel.proc is None and "执行失败（退出码 2）" == panel.hint.text())
panel._append_output("x" * 250_010)
check("长日志有上限和截断标志", len(panel._buffer) == 250_000 and panel._truncated)

win.open_panel("8")
clean = win._panels["8"]
root = Path(test_dir.name).resolve()
book = root / "Learning/LaTeXNotes/临时 目录"
book.mkdir(parents=True)
paths = [book / f"{i}.aux" for i in range(11)]
for path in paths:
    path.write_bytes(b"fixture")
(book / "main.fls").write_text("".join(f"OUTPUT {p.name}\n" for p in paths),
                               encoding="utf-8", newline="")
clean.spec = {**clean.spec, "script": Path(__file__).resolve(),
              "build": lambda v: ["--fixture-clean", str(root), *actions._build_clean_aux(v)]}
clean.widgets["write"].setChecked(True)
original = clean._ask_approval


def respond(files, repo):
    check("清理列出完整绝对路径", files == list(map(str, paths)) and not repo)
    QtCore.QTimer.singleShot(0, click_dialog)
    return original(files, repo)


def click_dialog():
    dialog = app.activeModalWidget()
    buttons = {b.text(): b for b in dialog.findChildren(QtWidgets.QPushButton)}
    check("确认框默认取消", buttons["取消"].isDefault())
    if "公开发布" in buttons:
        entry = dialog.findChild(QtWidgets.QLineEdit)
        entry.setText("wrong/book")
        check("目标不符不能公开", not buttons["公开发布"].isEnabled())
        entry.setText("example/book")
        buttons["公开发布"].click()
    else:
        buttons[choice].click()


clean._ask_approval = respond
for choice in ("取消", "移到备份"):
    clean.run_btn.click()
    deadline = time.monotonic() + 15
    while clean.proc is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    check("清理进程退出", clean.proc is None, clean.hint.text())
    if choice == "取消":
        check("取消不误报完成", "取消" in clean.hint.text() and all(p.exists() for p in paths))
    else:
        check("确认后移到备份", clean.hint.text() == "已完成" and not any(p.exists() for p in paths)
              and len(list((root / ".workbuddy").rglob("*.aux"))) == 11)
        check("结果显示可恢复的批次目录", "产物备份：" in clean.result_summary.text())

QtCore.QTimer.singleShot(0, click_dialog)
check("公开确认返回完整目标", original(["main.tex"], "example/book") == "example/book")

pdf = dict(input="slides.pdf", outdir="", recursive=False, in_place=False, ccw=False, dry=False)
for opts in (pdf, dict(pdf, outdir="out", in_place=True)):
    try:
        actions._build_pdf_upright(opts)
    except ValueError:
        check("拒绝含糊的 PDF 写入方式", True)
    else:
        check("拒绝含糊的 PDF 写入方式", False)
check("PDF 仅显式覆盖", actions._build_pdf_upright(dict(pdf, in_place=True)) == ["slides.pdf", "--in-place"])

win.close()
print()
if fails:
    print("失败 {} 项：{}".format(len(fails), "、".join(fails)))
    sys.exit(1)
print("全部通过")
