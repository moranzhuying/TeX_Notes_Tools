#!/usr/bin/env python3
"""terms.py — 术语层入口（全量体检 / 注入块 / 节映射 / 表格体检 /
候选回流）

五项命令行入口都在工作区的 `.workbuddy/tools/terms/` 下，
本脚本**只负责调用**并把输出原样透传，判定逻辑一行都不复制：改判据只改
`.workbuddy` 那份。

| 项 | 脚本 | 干什么 |
|---|---|---|
| 全量体检 | `.workbuddy/tools/terms/health.py` | 结构体检 + 注入生成 + 统计一致 + 视图新鲜度，任一失败退出 1 |
| 注入体检 | `.workbuddy/tools/terms/glossary_inject.py --book <书> --check` | 注入块条数与字符数 |
| 节映射   | `.workbuddy/tools/terms/map_units.py [--book <书>]` | 重建术语—节映射，写 `outputs/terms/<书>.md` 与 `.json`；不带 `--book` 全量跑才更新 `summary.md` |
| 表格体检 | `.workbuddy/tools/terms/lint.py [--book <书>]` | 结构错误 + 语义错误 + 告警（判据以 `lint.py` 为准） |
| 候选回流 | `.workbuddy/tools/terms/absorb_candidates.py --book <书> --file <md>` | 本目 `record.md` 末尾「## 术语候选」→ 表内「待终审」，不加 `--write` 只预演 |

**不带参数运行就是交互面板**（从总面板进来就是这条路）：
回车默认跑全量体检，也可选
其余项，再按提示填书名（回车 = 全部书）或候选文件，跑完停在结果上，
回车回菜单。

    python -X utf8 WorkingTools/tools/terms/terms.py                    # 交互面板（回车 = 全量体检）
    python -X utf8 WorkingTools/tools/terms/terms.py list               # 只列五项，不执行
    python -X utf8 WorkingTools/tools/terms/terms.py health
    python -X utf8 WorkingTools/tools/terms/terms.py check  --book General_Topology
    python -X utf8 WorkingTools/tools/terms/terms.py map
    python -X utf8 WorkingTools/tools/terms/terms.py lint   --book General_Topology
    python -X utf8 WorkingTools/tools/terms/terms.py absorb --book General_Topology --file tmp/out.md

`check / map / lint / absorb / health`
之后的参数**原样转发**给对应脚本（health 无参数），写什么由那份脚本
自己定义（含 `--write`）。批量快捷方式（与上面的写法等价）：

    python -X utf8 WorkingTools/tools/terms/terms.py absorb --book General_Topology --file tmp/out.md --write

工作目录固定为工作区根：`--file` 的写法按工作区相对路径算（与
`.workbuddy` 的用法示例 `--file tmp/out.md` 一致）。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app_paths import workspace as _workspace  # noqa: E402 —— 路径见 app_paths

_WORKSPACE = _workspace()

#: 五项入口相对工具根目录定位。
_TOOLS_DIR = _WORKSPACE / ".workbuddy" / "tools"
_TERMS_DIR = _TOOLS_DIR / "terms"

#: （键，菜单标题，相对 `.workbuddy/tools/` 的脚本，固定前缀参数，
#: 该问什么）
#: "book" = 问书名（回车表示全部书，对 map / lint 有意义）
#: "file" = 先问书名再问候选文件
_ITEMS = [
    (
        "1",
        "注入体检（注入块条数 / 字符数）",
        "terms/glossary_inject.py",
        ["--check"],
        "book",
    ),
    ("2", "术语 × 目映射（全量跑才更新总表）", "terms/map_units.py", [], "book"),
    ("3", "表格体检（结构/语义错误与告警）", "terms/lint.py", [], "book"),
    (
        "4",
        "候选回流（模型输出 → 待终审，预演）",
        "terms/absorb_candidates.py",
        [],
        "file",
    ),
    ("5", "全量体检（结构 + 注入 + 统计 + 视图新鲜度）", "terms/health.py", [], "none"),
]

#: `terms.py <键名>` 的键名 → 项。键名取工具本名，方便记。
_ALIASES = {"check": "1", "map": "2", "lint": "3", "absorb": "4", "health": "5"}


def _python_exe() -> str:
    """跑工具的解释器。

    打包成 exe 后 `sys.executable` 是 exe 本身，拿它跑 .py
    等于让它去解析参数；
    改用手上装依赖的那个 venv（与 `panel_core.tool_python()` 同一处）。
    """
    if not getattr(sys, "frozen", False):
        return sys.executable
    base = Path.home() / ".workbuddy" / "binaries" / "python" / "envs" / "default"
    for rel in (("Scripts", "python.exe"), ("bin", "python")):
        cand = base.joinpath(*rel)
        if cand.is_file():
            return str(cand)
    return sys.executable


def _books() -> list[str]:
    """工作区里带 `GLOSSARY.md` 的书。"""
    notes = _WORKSPACE / "Learning/LaTeXNotes"
    if not notes.is_dir():
        return []
    return sorted(
        path.name for path in notes.iterdir() if (path / "GLOSSARY.md").is_file()
    )


def _run_item(key: str, extra: list[str]) -> int:
    """执行一项，输出原样透传。返回子进程退出码。"""
    item = next((match for match in _ITEMS if match[0] == key), None)
    if item is None:
        print(f"  未知项：{key}")
        return 2
    _no, title, name, prefix, _ask = item
    script = _TOOLS_DIR / name
    if not script.is_file():
        print(f"  × 未找到 {script}")
        print("    （术语层脚本在 .workbuddy/tools/ 下，工作区是不是换了位置？）")
        return 2

    cmd = [_python_exe(), "-X", "utf8", "-B", str(script)] + prefix + extra
    # flush：子进程直接写同一个 fd，本进程的 stdout
    # 还是行缓冲时会插到它后面
    print(f"  ▸ {title}", flush=True)
    print("    " + " ".join(cmd), flush=True)
    print(flush=True)
    try:
        return subprocess.run(cmd, cwd=str(_WORKSPACE)).returncode
    except OSError as exc:
        print(f"  启动失败：{exc}")
        return 2


def _ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        return ""


def _ask_book(required: bool) -> str | None:
    """问书名；返回 None 表示「全部书」（不带 --book）。"""
    names = _books()
    if not names:
        print("  工作区里没找到带 GLOSSARY.md 的书。")
        return None if not required else ""
    print("  可用书：" + "、".join(names))
    hint = "回车 = 全部书" if not required else "必填"
    name = _ask(f"  书名（{hint}，q 取消）: ")
    if name.lower() == "q":
        return None if not required else ""
    if not name:
        return None if not required else ""
    if name not in names:
        low = {item.lower(): item for item in names}
        if name.lower() in low:
            return low[name.lower()]
        print(f"  × 没有这本书：{name}")
        return None if not required else ""
    return name


def _show_menu() -> None:
    print("=" * 64)
    print("  术语（全量体检 / 注入块 / 节映射 / 表格体检 / 候选回流）")
    print("=" * 64)
    print(f"  工作区：{_WORKSPACE}")
    print(f"  脚本根：{_TOOLS_DIR}")
    print("-" * 64)
    for no, title, _name, _prefix, _ask in _ITEMS:
        print(f" {no:>2}. {title}")
    print("   0. 返回")
    print("-" * 64)


def _panel() -> int:
    if not _TERMS_DIR.is_dir():
        print(f"  × 术语层目录不存在：{_TERMS_DIR}")
        return 2
    while True:
        print()
        _show_menu()
        choice = _ask("\n  选择（回车 = 全量体检，0 返回）: ")
        if choice == "0" or choice.lower() == "q":
            return 0
        if not choice:
            choice = "5"
        item = next((match for match in _ITEMS if match[0] == choice), None)
        if item is None:
            continue
        _no, _title, _name, _prefix, what = item
        print()
        extra: list[str] = []
        if what in ("book", "file"):
            book = _ask_book(required=(what == "file"))
            if book:
                extra += ["--book", book]
            elif book == "":
                continue  # 输入了不存在的书名，回菜单
        if what == "file":
            path = _ask("  候选文件（工作区相对路径，如 tmp/out.md）: ")
            if not path:
                print("  没有给文件，回菜单。")
                continue
            extra += ["--file", path]
        code = _run_item(choice, extra)
        if code:
            print(f"\n  退出码 {code}")
        _ask("\n  回车回菜单…")  # 停在结果上，回车再回菜单


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    args = sys.argv[1:]
    if not args:
        return _panel()
    head = args[0].lower()
    if head in ("-h", "--help", "help"):
        print(__doc__.strip())
        return 0
    if head == "list":
        for no, title, name, _prefix, _ask in _ITEMS:
            print(f"{no}. {title}  →  {name}")
        return 0
    key = _ALIASES.get(head, head if head in {item[0] for item in _ITEMS} else None)
    if key is None:
        print(f"未知子命令：{args[0]}")
        print("可用：list / check / map / lint / absorb / （不带参数进交互面板）")
        return 2
    return _run_item(key, args[1:])


if __name__ == "__main__":
    sys.exit(main())
