#!/usr/bin/env python3
"""
build_exe.py — 在独立目录构建并自检图形面板。

    <venv>/Scripts/python.exe -X utf8 src/build_exe.py # 目录模式
    <venv>/Scripts/python.exe -X utf8 src/build_exe.py --onefile #
    单文件面板

每次构建使用新的目录，把 Git 已跟踪的公开 tools/ 文件放在 exe 同级。
可选工具依赖需要另外配置。自检通过后按输出路径启动产物。
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

_SRC = Path(__file__).resolve().parent  # <程序目录>/src/
_TOOLS = _SRC.parent  # <程序目录>
_RES = _TOOLS / "resources"  # 图标等资源
_DEFAULT_NAME = "LaTeX-Toolbox"
_BUILD = _TOOLS.parent / "tmp" / "build" / "workingtools"
_PUBLIC_EXTRA_FILES = {
    "tools/workspace_view.py",
    "tools/workspace.html",
    "tools/workspace.md",
    "tools/repository_status.py",
    "tools/latex_build.py",
    "tools/progress/context.js",
    "tools/progress/workbench_context.py",
    "tools/doc_audit/review_bindings.py",
    "tools/doc_audit/template_docs.py",
    "tools/new_note/check_template.py",
}
_PUBLIC_EXTRA_DIRS = {"preamble_sync", "template_check", "lesson_bundle"}


def _copy_tools(package):
    """复制 Git 已跟踪的工具与明确列出的公开候选模块。"""
    result = subprocess.run(
        ["git", "ls-files", "-z", "--", "tools/"],
        cwd=_TOOLS,
        check=True,
        stdout=subprocess.PIPE,
    )
    names = set(result.stdout.decode("utf-8").split("\0"))
    extras = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard", "-z", "--", "tools/"],
        cwd=_TOOLS,
        check=True,
        stdout=subprocess.PIPE,
    )
    for name in extras.stdout.decode("utf-8").split("\0"):
        parts = Path(name).parts
        if name in _PUBLIC_EXTRA_FILES or (
            len(parts) > 2 and parts[1] in _PUBLIC_EXTRA_DIRS
        ):
            names.add(name)
    count = 0
    for name in sorted(names):
        relative = Path(name)
        if len(relative.parts) < 2 or relative.parts[1] in {"sync_paths", "spec_sync"}:
            continue
        if "tests" in relative.parts or relative.name.startswith("test_"):
            continue
        if (
            relative.suffix not in {".py", ".html", ".js", ".md", ".example"}
            and relative.as_posix() != "tools/check_sensitive/pre-commit"
        ):
            continue
        source = _TOOLS / relative
        if source.is_symlink() or not source.resolve().is_relative_to(_TOOLS):
            raise ValueError(f"工具文件超出分发目录或为符号链接：{relative}")
        destination = package / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
        count += 1
    if not (package / "tools" / "app_paths.py").is_file():
        raise ValueError("缺少已跟踪的 tools/app_paths.py")
    return count


def main():
    ap = argparse.ArgumentParser(description="在新的隔离目录打包并自检图形面板")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument(
        "--onefile", action="store_true", help="生成单文件面板和单独的 tools/ 目录"
    )
    mode.add_argument("--onedir", action="store_true", help="生成目录模式（默认）")
    ap.add_argument(
        "--name", default=_DEFAULT_NAME, help="产物名称，只允许字母、数字和连字符"
    )
    ap.add_argument(
        "--build-root", type=Path, default=_BUILD, help="独立构建目录的父目录"
    )
    ap.add_argument(
        "--clean", action="store_true", help="兼容旧命令，每次构建已使用新目录和缓存"
    )
    args = ap.parse_args()
    reserved = {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
    if (
        not re.fullmatch(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*", args.name)
        or args.name.upper() in reserved
    ):
        ap.error("--name 须为非保留名称，只允许字母、数字和连字符")

    try:
        import importlib.util

        if importlib.util.find_spec("PyInstaller") is None:
            raise ImportError
    except ImportError:
        print(
            "缺少 PyInstaller。装到工具环境：\n"
            "  <venv>/Scripts/python.exe -m pip install pyinstaller "
            "--index-url https://mirrors.aliyun.com/pypi/simple/"
        )
        return 1

    if not (_SRC / "panel_qt.py").is_file():
        print("找不到 panel_qt.py")
        return 1
    build_root = args.build_root.resolve()
    try:
        build_root.mkdir(parents=True, exist_ok=True)
        build = Path(tempfile.mkdtemp(prefix="package-", dir=build_root))
    except OSError as exc:
        print(f"无法创建独立构建目录：{exc}", file=sys.stderr)
        return 1
    dist = build / "dist"
    package = dist if args.onefile else dist / args.name
    print(f"本次构建目录：{build}", flush=True)
    # PyInstaller 分析时会从 PATH 搜索原生库；
    # 让 Windows 的 DLL 搜索路径不受 PATH 上无关程序影响。
    windows = Path(os.environ.get("SystemRoot", "C:/Windows"))
    native_search = [
        Path(sys.executable).parent,
        Path(sys.base_prefix),
        windows / "System32",
        windows,
    ]
    env = dict(
        os.environ,
        PYINSTALLER_CONFIG_DIR=str(build / "cache"),
        PATH=os.pathsep.join(map(str, native_search)),
    )

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--windowed",  # 无控制台窗口；--exec 模式再挂新控制台
        "--name",
        args.name,
        "--distpath",
        str(dist),
        "--workpath",
        str(build / "work"),
        "--specpath",
        str(build),
        # 面板模块都在 src/ 下，入口也在那儿；把 src 加进搜索路径，
        # 否则 panel_core 里「先改 sys.path 再 import launcher」这条链
        # 静态分析看不到。
        "--paths",
        str(_SRC),
        "--hidden-import",
        "launcher",
        "--hidden-import",
        "concurrent.futures.thread",  # 供相邻 tools/workspace_view.py 使用
        # 窗口与 exe 图标由 make_icon.py 生成。
        "--icon",
        str(_RES / "tools.ico"),
        # 运行时窗口图标要从包里读，所以要把 ico 也打进去
        "--add-data",
        f"{_RES / 'tools.ico'};.",
        "--add-data",
        f"{_RES / 'panel_probe.py'};.",
        "--add-data",
        f"{_RES / 'panel-gui.html'};.",
        # 帮助文档随 exe 分发：断网也能看，且不依赖 src/
        "--add-data",
        f"{_RES / 'help'};help",
        # 没用到的大件，明确排掉以免被间接拉进来
        "--exclude-module",
        "tkinter",
        "--exclude-module",
        "PySide6.QtWebEngineCore",
        "--exclude-module",
        "PySide6.QtWebEngineWidgets",
        "--exclude-module",
        "PySide6.Qt3DCore",
        "--exclude-module",
        "PySide6.QtCharts",
        "--exclude-module",
        "PySide6.QtDataVisualization",
        "--exclude-module",
        "PySide6.QtMultimedia",
        "--exclude-module",
        "PySide6.QtQuick",
        "--exclude-module",
        "PySide6.QtQml",
    ]
    if args.onefile:
        cmd.append("--onefile")
    cmd.append(str(_SRC / "panel_qt.py"))

    print("开始打包…（首次会慢一些）")
    print(" ".join(cmd[:8]) + " …")
    started = time.time()
    target = package / (args.name + ".exe")
    try:
        subprocess.run(cmd, cwd=_SRC, env=env, check=True)
        if not target.is_file() or (
            not args.onefile and not (package / "_internal").is_dir()
        ):
            raise ValueError(f"缺少预期打包产物：{target}")
        count = _copy_tools(package)
        smoke_env = dict(
            env,
            APPDATA=str(build / "selftest-roaming"),
            LOCALAPPDATA=str(build / "selftest-local"),
            LATEX_TOOLBOX_PORTABLE="0",
            PYTHONDONTWRITEBYTECODE="1",
            PANEL_PYTHON=sys.executable,
        )
        with (build / "selftest.log").open("w", encoding="utf-8", newline="") as log:
            subprocess.run(
                [str(target), "--selftest"],
                cwd=package,
                env=smoke_env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
                timeout=60,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"打包或自检失败，诊断目录已保留：{build}\n{exc}", file=sys.stderr)
        return 1
    print(f"自检通过，包含 {count} 份工具文件，用时 {time.time() - started:.0f} 秒。")
    print(f"可用产物：{target}")
    print("应用及 tools/ 请一起保留。安装方式和工作区配置见 src/packaging.md。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
