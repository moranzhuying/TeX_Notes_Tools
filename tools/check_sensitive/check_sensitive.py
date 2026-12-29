#!/usr/bin/env python3
"""用项目扫描器检查暂存区新增文本、已跟踪文件或指定目录。"""

import argparse
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_BINARY_EXT = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".pdf",
    ".zip",
    ".gz",
    ".exe",
    ".dll",
    ".woff",
    ".woff2",
    ".ttf",
    ".otf",
    ".mp4",
    ".svgz",
    ".synctex",
    ".pyc",
}
_SKIP_DIRS = {".git", "__pycache__", ".workbuddy", "node_modules"}


def _scan_adapter():
    script = Path(__file__).resolve().parents[1] / "commit" / "commit.py"
    if not script.is_file():
        raise ValueError("未找到提交扫描接口。")
    spec = importlib.util.spec_from_file_location("workingtools_commit", script)
    if spec is None or spec.loader is None:
        raise ValueError("无法加载提交扫描接口。")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except (ImportError, OSError, SyntaxError) as error:
        raise ValueError("无法加载提交扫描接口。") from error
    methods = ("scan_sensitive", "scan_sensitive_lines")
    if not all(callable(getattr(module, name, None)) for name in methods):
        raise ValueError("提交扫描接口版本不匹配。")
    return module


def _git_output(*args, cwd=None):
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        check=True,
        creationflags=_NO_WINDOW,
    )
    return result.stdout.decode("utf-8")


def _repo_root():
    root = _git_output("rev-parse", "--show-toplevel").rstrip("\r\n")
    if not root:
        raise ValueError("无法确认 Git 仓库。")
    return Path(root)


def _tracked_files(root):
    output = _git_output("ls-files", "-z", cwd=root)
    for name in output.split("\0"):
        if name:
            yield root / name


def _directory_files(root):
    if not root.is_dir():
        raise ValueError("指定目录不可读取。")

    def fail(error):
        raise error

    for folder, dirs, files in os.walk(root, onerror=fail):
        dirs[:] = sorted(name for name in dirs if name not in _SKIP_DIRS)
        for name in sorted(files):
            yield Path(folder) / name


def _file_lines(files):
    for path in files:
        if path.suffix.lower() in _BINARY_EXT:
            continue
        if path.is_symlink():
            yield os.readlink(path)
            continue
        with path.open(encoding="utf-8") as source:
            yield from (line.rstrip("\r\n") for line in source)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument(
        "--tracked", action="store_true", help="检查当前工作区里的全部已跟踪文件"
    )
    scope.add_argument("--dir", type=Path, help="递归检查指定目录")
    args = parser.parse_args(argv)

    try:
        adapter = _scan_adapter()
        if args.dir is not None:
            label = "指定目录"
            counts = adapter.scan_sensitive_lines(
                _file_lines(_directory_files(args.dir))
            )
        else:
            root = _repo_root()
            if args.tracked:
                label = "全部已跟踪文件"
                counts = adapter.scan_sensitive_lines(_file_lines(_tracked_files(root)))
            else:
                label = "暂存区新增内容"
                counts = adapter.scan_sensitive()
    except UnicodeError:
        print("[中止] 扫描输入不是有效的 UTF-8。", file=sys.stderr)
        return 2
    except (OSError, subprocess.SubprocessError):
        print("[中止] 无法读取 Git 仓库或扫描输入。", file=sys.stderr)
        return 2
    except ValueError as error:
        print(f"[中止] {error}", file=sys.stderr)
        return 2

    word_count, path_count = counts
    if word_count or path_count:
        print(
            f"[拦截] {label}命中词表 {word_count} 次、路径模式 {path_count} 行，原文已隐藏。",
            file=sys.stderr,
        )
        return 1
    print(f"[通过] {label}未命中。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
