#!/usr/bin/env python3
"""launcher.py — 工具集总面板。

WorkingTools 下每个工具各占一个子目录，本脚本是它们的统一入口：

| 目录        | 工具                                                       |
|-------------|------------------------------------------------------------|
| `git-setup/`       | Git 基本信息（环境检测 / 账户 / SSH）                |
| `manager/`         | 笔记工作区管理（仓库状态 / 批量提交 / 建仓库）        |
| `symbols/`         | 符号库管理（提取 / 回填 / 删除 / 修改 / 分发计划）    |
| `progress/`        | 写作工作台（启动配置 / 服务 / 保存层）                |
| `new_note/`        | 从模板新建笔记                                       |
| `outline_tool/`    | 大纲的创建 / 导出 / 校验                              |
| `note_tools/`      | 单本笔记的入口（提交 / 习题模式）                     |
| `clean-aux/`       | 清理编译产物                                         |
| `terms/`           | 术语（注入块 / 节映射 / 表格体检 / 候选回流）        |
| `repo-check/`      | 仓库体检                                             |
| `check_sensitive/` | 提交前本机信息扫描（`pre-commit` 钩子模板也在这里）   |
| `sync_paths/`      | 配置路径检查与修复                                   |
| `commit/`          | 一键提交                                             |
| `video2text/`      | 视频转文字（默认只取字幕；无字幕默认停止，显式 auto/whisper 或 --force-whisper 才走本地 whisper 转写） |
| `materials_check/` | 素材核对（图数 / TOC 全集）                          |
| `spec_sync/`       | 项目规范副本一致性（检查 / 同步）                     |
| `pdf-upright/`     | PDF 转正（横躺课件就地转正为 16:9）                  |
| `watch-notes/`     | 本地变更报告（监测与历史裁剪，不自动提交）            |
| `doc_audit/`       | 文档体检（悬空引用 / 覆盖数 / 目录清单 / 滞后 / 字符上限） |
| `sensitive_scan/`  | 敏感词扫描（提示词守卫 / 全库体检）                   |
| `doc-hygiene/`     | 文档卫生（过时引用 / 风格违规 / 检查点积压 / 常驻监测）   |

**一个面板选项对应一个工具目录**，脚本、说明与配置都放在自己目录里，
互不混。
选项 4 为 progress/ 的工作台入口。
部分项直接带参数跑完之后回到面板（10 / 11 / 17 / 18 / 19 / 20），
其余各项都是**进入自己的交互面板**，
在里面就能完成操作（不必再敲命令行参数）。

用法：
    python launcher.py

要图形界面推荐同目录的 `panel_qt.py`（Qt 桌面窗口）；
`panel_gui.py` 为本地网页备用版，MENU 与本文件共用。
"""

import os
import shlex
import subprocess
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if getattr(sys, "frozen", False):
    # 打包进 exe 时 __file__ 在解包临时目录；脚本始终在 exe 旁的 tools/
    # 下。
    _TOOLS_ROOT = Path(sys.executable).resolve().parent
    _SCRIPT_ROOT = _TOOLS_ROOT / "tools"
    if not _SCRIPT_ROOT.is_dir():  # 老布局：脚本与 exe 同目录
        _SCRIPT_ROOT = _TOOLS_ROOT
else:
    _SCRIPT_ROOT = _HERE.parent / "tools"  # WorkingTools/tools
    _TOOLS_ROOT = _HERE.parent  # WorkingTools
_WORKSPACE = _TOOLS_ROOT.parent

# （序号，标题，相对脚本路径，运行方式，分组）
# 面板 = 前台运行，退出后回到本面板
# 后台 / 后台：附加参数 = 启动后立即返回（服务类）
# 参数 = 前台运行并附加命令行参数
MENU = [
    (
        "1",
        "设置 git 基本信息（环境检测 / 账户 / SSH）",
        "git-setup/git_setup.py",
        "面板",
        "核心工具",
    ),
    (
        "2",
        "笔记工作区管理（仓库状态 / 批量提交 / 建仓库）",
        "manager/manager.py",
        "面板",
        "核心工具",
    ),
    ("3", "符号库管理", "symbols/symbols.py", "面板", "核心工具"),
    (
        "4",
        "写作工作台（启动配置 / 默认只读）",
        "progress/workbench_launcher.py",
        "面板",
        "核心工具",
    ),
    ("5", "从模板新建笔记", "new_note/new_note.py", "面板", "创建与维护"),
    (
        "6",
        "大纲工具（创建 / 导出 / 校验）",
        "outline_tool/outline_tool.py",
        "面板",
        "创建与维护",
    ),
    (
        "7",
        "笔记工具（提交 / 习题模式 / 补导引小结）",
        "note_tools/note_tools.py",
        "面板",
        "创建与维护",
    ),
    (
        "8",
        "清理编译产物（aux / log / xdv …）",
        "clean-aux/clean_aux.py",
        "面板",
        "创建与维护",
    ),
    (
        "21",
        "术语（注入块 / 节映射 / 表格体检 / 候选回流）",
        "terms/terms.py",
        "面板",
        "创建与维护",
    ),
    (
        "9",
        "仓库体检（规范 / 误跟踪 / 未提交）",
        "repo-check/repo_check.py",
        "面板",
        "信息安全与提交",
    ),
    (
        "10",
        "提交前本机信息扫描（全量体检）",
        "check_sensitive/check_sensitive.py",
        "参数:--tracked",
        "信息安全与提交",
    ),
    (
        "11",
        "配置路径检查与修复",
        "sync_paths/sync_paths.py",
        "参数:--check",
        "信息安全与提交",
    ),
    ("12", "提交本工具集到 GitHub", "commit/commit.py", "面板", "信息安全与提交"),
    (
        "13",
        "视频转文字（默认只取字幕 / 无字幕需显式转写）",
        "video2text/video2text.py",
        "面板",
        "素材与转写",
    ),
    (
        "20",
        "素材核对（图数 / TOC 全集）",
        "materials_check/materials_check.py",
        "参数:--root {workspace}",
        "素材与转写",
    ),
    (
        "14",
        "项目规范副本一致性（检查 / 同步）",
        "spec_sync/spec_sync.py",
        "面板",
        "信息安全与提交",
    ),
    (
        "15",
        "PDF 转正（横躺课件就地转正 16:9）",
        "pdf-upright/pdf_upright.py",
        "面板",
        "PDF 处理",
    ),
    (
        "16",
        "笔记目录监测（本地变更报告）",
        "watch-notes/watch_notes.py",
        "面板",
        "运行监测",
    ),
    (
        "17",
        "文档体检（悬空引用 / 覆盖数 / 目录清单 / 滞后）",
        "doc_audit/doc_audit.py",
        "参数:--root {workspace}",
        "信息安全与提交",
    ),
    (
        "18",
        "敏感词扫描（提示词守卫 / 全库体检）",
        "sensitive_scan/scan.py",
        "参数:--audit {workspace}",
        "信息安全与提交",
    ),
    (
        "19",
        "文档卫生（过时引用 / 风格）",
        "doc-hygiene/doc_hygiene.py",
        "参数:--root {workspace}",
        "信息安全与提交",
    ),
]

SUBMIT_NO = "12"  # 打 * 标记的那一项


def clear():
    """清屏，使画面只保留当前内容（与 symbols.py / manager.py
    保持一致）。
    """
    try:
        subprocess.run(
            ["cmd", "/c", "cls"] if os.name == "nt" else ["clear"], check=False
        )
    except Exception:
        print("\n" * 40)


def _show_menu():
    print("=" * 64)
    print("  LaTeX 笔记工具集")
    print("=" * 64)
    print(f"  工作区：{_WORKSPACE}")
    print(f"  工具根：{_TOOLS_ROOT}")
    print(f"  脚本根：{_SCRIPT_ROOT}")
    print("-" * 64)
    group = None
    for no, title, _rel, _mode, grp in MENU:
        if grp != group:
            print(f"  ── {grp} ──")
            group = grp
        mark = "*" if no == SUBMIT_NO else " "
        print(f" {mark}{no:>2}. {title}")
    print("-" * 64)
    print("   0. 退出")
    print("=" * 64)


def split_args(text):
    """按 Windows 习惯拆附加参数：反斜杠是路径分隔符，不当转义符。

    shlex 默认 posix 模式会把 `--out D:\\a\\b` 里的反斜杠吃掉，
    路径变成 `D:ab`。posix=False 保留引号，这里再手工去掉成对的引号。
    """
    try:
        parts = shlex.split(text, posix=False)
    except ValueError as error:
        raise ValueError(f"附加参数写法有误：{error}") from error
    return [
        (
            part[1:-1]
            if len(part) >= 2 and part[0] == part[-1] and part[0] in "\"'"
            else part
        )
        for part in parts
    ]


def menu_args(mode, workspace):
    if not mode.startswith(("参数:", "后台:")):
        return []
    return [
        str(workspace) if arg == "{workspace}" else arg
        for arg in split_args(mode.split(":", 1)[1])
    ]


def run(item):
    """执行菜单项。返回 False 表示无需等待回车。"""
    _no, _title, rel, mode, _grp = item
    script = _SCRIPT_ROOT / rel
    if not script.is_file():
        print(f"  × 未找到 {rel}")
        return True

    args = [sys.executable, str(script)]
    try:
        sys.path.insert(0, str(_SCRIPT_ROOT))
        import app_paths

        args += menu_args(mode, app_paths.workspace())
        if mode == "后台" or mode.startswith("后台:"):
            subprocess.Popen(args, cwd=str(script.parent))
            print("  已在后台启动，本面板可继续使用。")
            return False
        subprocess.run(args, cwd=str(script.parent))
    except KeyboardInterrupt:
        print("\n  已中断。")
    except (OSError, ValueError) as error:
        print(f"  启动失败：{error}")
    return True


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    while True:
        clear()
        _show_menu()
        try:
            choice = input("\n  选择（回车退出）: ").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if not choice or choice == "0":
            break

        item = next((match for match in MENU if match[0] == choice), None)
        if item is None:
            continue

        clear()
        print("=" * 64)
        print(f"  【{item[0]}】{item[1]}")
        print("=" * 64)
        print()

        if run(item):
            try:
                input("\n  按回车返回面板…")
            except (EOFError, KeyboardInterrupt):
                break

    clear()
    print("  已退出工具集面板。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
