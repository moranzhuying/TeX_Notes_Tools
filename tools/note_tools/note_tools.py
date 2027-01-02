#!/usr/bin/env python3
r"""note_tools.py — 单本笔记的工具入口。

笔记目录里各有两个脚本，但它们必须在**笔记目录内**运行（`commit.py`
依赖同目录的
`.git`，`setup_mode.py` 读写同目录的 `Content/` 与 `ExerciseBook/`）。
写笔记时
直接 `cd` 进去跑最顺手；本工具是给「想在面板里操作」的场合用的。

除上面两个脚本外，这里还有一项**补导引与小结**：按 new_note.py 的规则，
给选中的
笔记补 `intro.tex`（本章导引）与各级 `Summary/`（小结），并把 `\input`
插进对应的
`index.tex`。只补缺、不覆盖，可以反复跑。

    python note_tools.py
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

#: 启动外部命令时不弹控制台窗口（GUI 子系统程序调控制台程序会弹黑窗）
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


_TOOL_DIR = Path(__file__).resolve().parent  # <程序目录>/tools/note_tools/
_TOOLS_DIR = _TOOL_DIR.parent  # <程序目录>/tools/
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app_paths  # noqa: E402
from app_paths import workspace as _workspace  # noqa: E402 —— 路径见 app_paths

_WORKSPACE = _workspace()  # 工作区根
_MANAGER_CONF = app_paths.conf_file("manager", "manager.conf")

# 导引与小结的实现只在 new_note.py 里有一份，这里复用它，
# 避免两边规则跑偏
sys.path.insert(0, str(_TOOLS_DIR / "new_note"))
try:
    import new_note  # noqa: E402
except ImportError as _exc:  # 缺文件/语法错误不应让「提交并推送」这类无关功能一起崩
    new_note = None
    _NEW_NOTE_IMPORT_ERROR = _exc


def _clear():
    """清屏，使画面只保留当前内容（与其它工具保持一致）。"""
    try:
        subprocess.run(
            ["cmd", "/c", "cls"] if os.name == "nt" else ["clear"], check=False
        )
    except Exception:
        print("\n" * 40)


def _pause():
    print()
    try:
        input("按回车返回…")
    except EOFError:
        pass


def _read_conf(path):
    mapping = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("#") or "=" not in line:
                continue
            k, text = line.split("=", 1)
            mapping[k.strip()] = text.strip()
    return mapping


def _notes_root():
    """笔记根目录：优先取 manager.conf 的 root，其次用工作区下的
    Learning/LaTeXNotes。
    """
    cfg = _read_conf(_MANAGER_CONF)
    root = cfg.get("root", "")
    if root:
        path = Path(os.path.expandvars(root))
        if path.is_dir():
            return path
    guess = _WORKSPACE / "Learning/LaTeXNotes"
    return guess if guess.is_dir() else None


def _list_notes(root):
    ignore = {
        part for part in _read_conf(_MANAGER_CONF).get("ignore", "").split(",") if part
    }
    out = []
    for path in sorted(root.iterdir()):
        if not path.is_dir() or path.name.startswith(".") or path.name.startswith("_"):
            continue
        if path.name in ignore or "Archieved" in path.name:
            continue
        if not (path / "main.tex").is_file():
            continue
        out.append(path)
    return out


def _changed_count(note):
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(note),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            creationflags=_NO_WINDOW,
        )
        return len([ln for ln in result.stdout.splitlines() if ln.strip()])
    except Exception:
        return -1


def _pick_note(root, name=None):
    """选一本笔记。给了 name 就直接用（图形面板没有标准输入可提问）。"""
    if name:
        cand = root / str(name).strip()
        if cand.is_dir():
            print(f"  笔记根目录：{root}")
            print(f"  选定笔记：{cand.name}")
            return cand
        print(f"  × 在 {root} 下没有笔记「{name}」")
        return None
    notes = _list_notes(root)
    if not notes:
        print(f"  × 在 {root} 下没有找到笔记（需含 main.tex 的子目录）")
        return None

    print(f"  笔记根目录：{root}\n")
    for i, note in enumerate(notes, 1):
        item = _changed_count(note)
        tag = "未提交改动" if item > 0 else "无改动"
        print(f"    {i}. {note.name:<42} {item if item >= 0 else '?'} 项（{tag}）")
    print("    0. 返回\n")

    while True:
        try:
            ans = input("  选择笔记编号：").strip()
        except (EOFError, KeyboardInterrupt):
            return None
        if ans == "0" or not ans:
            return None
        if ans.isdigit() and 1 <= int(ans) <= len(notes):
            return notes[int(ans) - 1]


def _run_in_note(note, script_name):
    script = note / script_name
    if not script.is_file():
        print(f"  × {note.name} 下没有 {script_name}")
        return 1
    # 打包成 exe 时没有外部 Python，让 exe 自己当解释器（--exec 模式）
    cmd = (
        [sys.executable, "--exec", script_name]
        if getattr(sys, "frozen", False)
        else [sys.executable, script_name]
    )
    try:
        # 捕获输出转回自己的 stdout，否则子脚本的打印在面板里看不到
        result = subprocess.run(
            cmd,
            cwd=str(note),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_NO_WINDOW,
        )
        if result.stdout:
            print(result.stdout.rstrip())
        if result.stderr:
            print(result.stderr.rstrip())
        return result.returncode
    except KeyboardInterrupt:
        print("\n  已中断。")
        return 130
    except OSError as error:
        print(f"  × 启动失败：{error}")
        return 1


# 补导引与小结


def _pick_intro_summary_scope(choice=None):
    """问加哪些。返回 (do_intro, do_summary)；取消返回 None。

    给了 choice 就直接用：both/intro/summary，或 1/2/3。
    """
    if choice is not None:
        text = str(choice).strip().lower()
        if text in ("", "1", "both"):
            return True, True
        if text in ("2", "intro"):
            return True, False
        if text in ("3", "summary"):
            return False, True
        return None
    print("    1. 导引＋小结（默认）")
    print("    2. 只加导引（各章 intro.tex）")
    print("    3. 只加小结（各级 Summary/）")
    print("    0. 返回")
    while True:
        try:
            text = input("\n  选择：").strip()
        except (EOFError, KeyboardInterrupt):
            return None
        if text == "0":
            return None
        if text in ("", "1"):
            return True, True
        if text == "2":
            return True, False
        if text == "3":
            return False, True
        print("  请回答 1 / 2 / 3 / 0。")


def _quiet(_msg):
    """干跑时吞掉明细，只留我们自己排版的摘要。"""


def _action_intro_summary(note, scope=None, assume_yes=False):
    """按 new_note.py 的规则给一本笔记补导引
    与小结（只补缺、不覆盖）。
    """
    _clear()
    print("=" * 62)
    print(f"  补导引与小结：{note.name}")
    print("=" * 62)
    if new_note is None:
        print(f"  × 无法导入 new_note.py：{_NEW_NOTE_IMPORT_ERROR}")
        print("    请检查 WorkingTools/tools/new_note/ 是否存在且无语法错误。")
        return 1

    if scope is None:
        scope = _pick_intro_summary_scope()
    elif isinstance(scope, str):
        # 图形面板直接给 "both"/"intro"/"summary"
        scope = _pick_intro_summary_scope(scope)
    if scope is None:
        return 2
    do_intro, do_summary = scope

    try:
        levels, _depth, created, touched, skipped = new_note.add_intro_summary(
            note, do_intro=do_intro, do_summary=do_summary, dry=True, log=_quiet
        )
    except new_note.OutlineError as error:
        print(f"\n  × {error}")
        return 1

    print(f"\n  层级模式：{new_note.describe_levels(levels)}")
    if not created and not touched:
        print(f"  没有要动的 —— 导引与小结都在，跳过已存在 {len(skipped)} 处。")
        return 0
    print(
        f"  将新建 {len(created)} 个文件，改动 {len(touched)} 个 index.tex，"
        f"跳过已存在 {len(skipped)} 处"
    )
    for record in created[:20]:
        print(f"    ＋ {record}")
    if len(created) > 20:
        print(f"    …（其余 {len(created) - 20} 个文件）")
    for record in touched[:10]:
        print(f"    ~ {record}")
    if len(touched) > 10:
        print(f"    …（其余 {len(touched) - 10} 个 index.tex）")

    try:
        ans = "yes" if assume_yes else input("\n  确认执行？[y/N]：").strip().lower()
    except (EOFError, KeyboardInterrupt):
        ans = ""
    if ans not in ("y", "yes"):
        print("  已取消。")
        return 2

    try:
        levels, _depth, created, touched, _skipped = new_note.add_intro_summary(
            note,
            levels=levels,
            do_intro=do_intro,
            do_summary=do_summary,
            dry=False,
            log=_quiet,
        )
    except (new_note.OutlineError, OSError) as error:
        print(f"\n  × 写入失败：{error}")
        return 1

    print(f"\n  完成：新建 {len(created)} 个文件，改动 {len(touched)} 个 index.tex。")
    print("  改动尚未提交 —— 用「提交并推送」或笔记目录里的 commit.py。")
    return 0


def _parse_cli(argv):
    """解析非交互子命令（图形面板用）。"""
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--note", help="笔记目录名；给了就跳过选本菜单")
    ap.add_argument(
        "--action",
        choices=("commit", "exercise", "intro-summary"),
        help="要做的动作；给了就只做这一件事",
    )
    ap.add_argument(
        "--scope", choices=("both", "intro", "summary"), help="补导引小结的范围"
    )
    ap.add_argument("--yes", action="store_true", help="补导引小结免确认")
    known, _unknown = ap.parse_known_args(argv)
    return known


def _run_action(note, cli):
    """执行一个指定动作（非交互）。"""
    if cli.action == "commit":
        return _run_in_note(note, "commit.py")
    elif cli.action == "exercise":
        return _run_in_note(note, "setup_mode.py")
    elif cli.action == "intro-summary":
        return _action_intro_summary(note, scope=cli.scope, assume_yes=cli.yes)
    return 0


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    cli = _parse_cli(sys.argv[1:])
    root = _notes_root()
    _clear()
    print("=" * 62)
    print("  笔记工具")
    print("=" * 62)
    if not root:
        print(
            "  × 未找到笔记根目录（请在 manager 里设置，或确认 Learning/LaTeXNotes 存在）"
        )
        return 1

    note = _pick_note(root, cli.note)
    if note is None:
        _clear()
        return 2 if cli.note else 0

    if cli.action:
        return _run_action(note, cli)

    while True:
        _clear()
        print("=" * 62)
        print(f"  {note.name}")
        print("=" * 62)
        print("    1. 提交并推送（调用该笔记的 commit.py）")
        print("    2. 切换习题编排模式（调用该笔记的 setup_mode.py）")
        print("    3. 补导引与小结（章导引 / 各级小结，只补缺）")
        print("    0. 返回")
        print("=" * 62)
        try:
            text = input("\n  选择：").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if text == "0" or not text:
            break
        if text == "1":
            _run_in_note(note, "commit.py")
            _pause()
        elif text == "2":
            _run_in_note(note, "setup_mode.py")
            _pause()
        elif text == "3":
            _action_intro_summary(note)
            _pause()

    _clear()
    return 0


if __name__ == "__main__":
    sys.exit(main())
