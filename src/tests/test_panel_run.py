# -*- coding: utf-8 -*-
"""面板回归测试二：真跑一个工具，并在它跑的过程中切走再切回。

    <venv>/Scripts/python.exe -X utf8 src/tests/test_panel_run.py

验证的是「切页保活」最关键的一条：面板从布局里摘下来之后，QProcess 还在跑，
输出落在被藏起来的面板里，卡片状态也会更新。以随包公开探针为子进程。
"""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC))

import panel_config as cfg  # noqa: E402

test_root = SRC.parent.parent / "tmp" / "build"
test_root.mkdir(parents=True, exist_ok=True)
test_dir = tempfile.TemporaryDirectory(prefix="panel-run-", dir=test_root)
cfg.CONFIG_PATH = Path(test_dir.name) / "panel-config.json"

import panel_qt  # noqa: E402
import panel_actions as actions  # noqa: E402
import panel_core as core  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

fails = []


def check(name, cond, detail=""):
    print(("PASS  " if cond else "FAIL  ") + name + ("  " + detail if detail else ""))
    if not cond:
        fails.append(name)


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

win.close()
print()
if fails:
    print("失败 {} 项：{}".format(len(fails), "、".join(fails)))
    sys.exit(1)
print("全部通过")
