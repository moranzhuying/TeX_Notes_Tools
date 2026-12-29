#!/usr/bin/env python3
"""clean_aux.py — 清理 LaTeX 编译产物。

编译一次就会留下 `.aux/.log/.xdv/.fls/...` 一堆中间文件。
它们都被各仓库的
`.gitignore` 忽略、不会误提交，但会一直堆积占地方。

本工具按目录分组列出占用，确认后移入备份。

**不带参数运行就是交互面板**（从总面板进来就是这条路）：
列出各仓库占用后，
直接填序号选要清的（`a` 全部、`1,3` 或 `2-4` 选几个），不用记选项。

    python clean_aux.py                # 交互面板
    python clean_aux.py --write        # 确认后移至备份
    python clean_aux.py --write --yes  # 超过十项仍需确认
    python clean_aux.py --with-pdf     # 连同 PDF 一起清
    python clean_aux.py --area notes   # 只处理某区域：notes / template / tools / all

仅处理同目录 .fls 记录的未跟踪产物，默认保留 PDF。
"""

import argparse
import json
import os
import stat
import sys
from datetime import date
from pathlib import Path
from tempfile import mkdtemp

# 工作区来自 app_paths：安装形态读配置，便携形态回退程序目录的父级
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app_paths import workspace as _workspace  # noqa: E402 —— 路径见 app_paths
from repository_status import git_read, has_git_entry  # noqa: E402

WORKSPACE = _workspace()

# 编译中间产物（可再生，删了没关系）
_AUX_EXT = {
    ".aux",
    ".log",
    ".out",
    ".toc",
    ".lof",
    ".lot",
    ".fls",
    ".fdb_latexmk",
    ".synctex.gz",
    ".synctex",
    ".bbl",
    ".blg",
    ".dvi",
    ".xdv",
    ".listing",
    ".nav",
    ".snm",
    ".vrb",
    ".idx",
    ".ind",
    ".ilg",
    ".run.xml",
}

# 区域名 → 相对工作区的目录（"all" 表示扫整个工作区）
_AREAS = {
    "notes": "Learning/LaTeXNotes",
    "template": "Learning/LaTeXTemplate",
    "tools": "WorkingTools",
}

# 默认不扫的区域：outputs 是混合交付区（含重要产物），SkillProjects
# 是探针副本
_SKIP_DIRS = {
    ".git",
    "__pycache__",
    "node_modules",
    ".workbuddy",
    "outputs",
    "SkillProjects",
    "_logs",
    "_state",
    "blobs",
}


def _human(count):
    return f"{count / 1048576:.1f} MB" if count >= 1048576 else f"{count / 1024:.0f} KB"


def _protected(path, cache):
    for repo in path.parents:
        if not has_git_entry(repo):
            continue
        if repo not in cache:
            listing = git_read(repo, "ls-files", "-z")
            cache[repo] = (
                None
                if listing is None or listing.returncode
                else {os.path.normcase(item) for item in listing.stdout.split("\0")}
            )
        known = cache[repo]
        return (
            known is None
            or os.path.normcase(path.relative_to(repo).as_posix()) in known
        )
    return False


def fingerprint(path):
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or path.resolve() != path
        or info.st_nlink > 1
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        return None
    return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_size


def _recorder_outputs(manifest):
    cwd = manifest.parent
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if line.startswith("PWD "):
            value = Path(line[4:])
            cwd = value if value.is_absolute() else manifest.parent / value
        elif line.startswith("OUTPUT "):
            output = cwd / line[7:]
            if output.parent.resolve() == manifest.parent:
                yield manifest.parent / output.name


def collect(root, with_pdf):
    """从构建记录收集同目录输出，保留受控或归属不明的文件。"""
    root = root.resolve()
    found, tracked, seen = {}, {}, set()
    for dirpath, dirnames, filenames in os.walk(root):
        folder = Path(dirpath)
        dirnames[:] = [
            name
            for name in dirnames
            if name not in _SKIP_DIRS and (folder / name).resolve() == folder / name
        ]
        for name in filenames:
            manifest = folder / name
            if manifest.suffix.lower() != ".fls":
                continue
            try:
                if fingerprint(manifest) is None or _protected(manifest, tracked):
                    continue
                outputs = list(_recorder_outputs(manifest))
            except (OSError, UnicodeError):
                continue
            for path in outputs:
                if path in seen or _protected(path, tracked):
                    continue
                suffixes = ("".join(path.suffixes[-2:]), path.suffix.lower())
                if not (
                    any(suffix.lower() in _AUX_EXT for suffix in suffixes)
                    or with_pdf
                    and path.suffix.lower() == ".pdf"
                ):
                    continue
                try:
                    identity = fingerprint(path)
                except OSError:
                    continue
                if identity is not None:
                    seen.add(path)
                    found.setdefault(str(path.parent), []).append((path, identity))
    return found


def _scan(root, with_pdf):
    """扫描 + 打印分组。返回有序的 [(仓库相对路径, [(文件, 大小), ...]),
    ...]。
    """
    found = collect(root, with_pdf)
    groups = [(k, found[k]) for k in sorted(found)]
    if not groups:
        print("没有找到符合条件的编译产物。")
        return []

    total_files = total_size = 0
    for i, (key, items) in enumerate(groups, 1):
        count = len(items)
        size = sum(identity[-1] for _, identity in items)
        total_files += count
        total_size += size
        kinds = sorted(
            {(item.suffix.lower() or item.name.split(".")[-1]) for item, _ in items}
        )
        print(f"  {i}. {key}")
        print(f"       {count} 个文件  {_human(size)}   {', '.join(kinds[:8])}")
        for path, _ in items:
            print(f"       {path}")

    print()
    print(f"合计：{total_files} 个文件，{_human(total_size)}")
    return groups


def _parse_selection(text, count):
    """`1,3` / `2-4` / `a` → 序号列表（1 基）。空串或非法返回 None。"""
    title = text.strip().lower()
    if title in ("a", "all", "*"):
        return list(range(1, count + 1))
    picked = []
    for piece in title.replace(" ", "").split(","):
        if not piece:
            continue
        if "-" in piece:
            lo, _, hi = piece.partition("-")
            if not (lo.isdigit() and hi.isdigit()):
                return None
            picked += list(range(int(lo), int(hi) + 1))
        elif piece.isdigit():
            picked.append(int(piece))
        else:
            return None
    picked = sorted({i for i in picked if 1 <= i <= count})
    return picked or None


def delete_items(items):
    """把核验过的产物移出构建目录，保留完整备份。"""
    removed = failed = freed = 0
    backup_root = WORKSPACE.resolve() / ".workbuddy/backup/clean-aux"
    try:
        if backup_root.resolve() != backup_root:
            raise OSError("备份目录经过链接或目录联接")
        backup_root.mkdir(parents=True, exist_ok=True)
        backup = Path(mkdtemp(prefix=date.today().isoformat() + "-", dir=backup_root))
    except OSError as error:
        print(f"  × 无法建立产物备份：{error}")
        return 0, len(items), 0
    print(f"  产物备份：{backup}")
    for path, identity in items:
        try:
            relative = path.resolve().relative_to(WORKSPACE.resolve())
            if (
                not relative.parts
                or identity is None
                or fingerprint(path) != identity
                or _protected(path, {})
            ):
                raise ValueError("文件或 Git 跟踪状态在预览后变化")
            destination = backup / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            if (
                destination.resolve() != destination
                or destination.exists()
                or destination.is_symlink()
            ):
                raise ValueError("备份目标已存在或经过链接")
            path.rename(destination)
            removed += 1
            freed += identity[-1]
        except (OSError, ValueError) as cause:
            failed += 1
            print(f"  × 移出失败：{path}（{cause}）")
    return removed, failed, freed


def confirm(prompt):
    try:
        return input(f"{prompt} [y/N] ").strip().lower() in ("y", "yes")
    except (EOFError, KeyboardInterrupt):
        print("\n已取消。")
        return False


def _interactive():
    """没有参数时列出分组供选择，确认后移到备份。"""
    area, with_pdf = "all", False
    had_failure = False
    while True:
        scan_root = WORKSPACE if area == "all" else (WORKSPACE / _AREAS[area])
        print("=" * 64)
        print("  清理 LaTeX 编译产物")
        print("=" * 64)
        print(
            f"  区域：{area}"
            + ("（整个工作区）" if area == "all" else f" → {_AREAS[area]}")
            + f"　　PDF：{'一起清理' if with_pdf else '保留'}"
        )
        print()
        if not scan_root.is_dir():
            print(f"  × 目录不存在：{scan_root}")
            return 1
        groups = _scan(scan_root, with_pdf)
        if not groups:
            return int(had_failure)

        print()
        print("  要将哪些产物移至备份？")
        print("     a        移出全部列出的产物")
        print("     1 或 1,3 或 2-4   只移出这几个序号")
        print("     p        连 PDF 一起处理（再列一次）")
        print("     notes / template / tools / all   换区域")
        print("     回车     保持原状，退出")
        try:
            ans = input("\n  选择：").strip()
        except (EOFError, KeyboardInterrupt):
            break
        low = ans.lower()
        if not low:
            break
        if low == "p":
            with_pdf = not with_pdf
            continue
        if low in ("all", *_AREAS):
            area = low
            continue
        picked = _parse_selection(low, len(groups))
        if not picked:
            print("  × 没看懂，用 a / 序号 / p / 区域名 / 回车。")
            continue

        targets = [it for i in picked for it in groups[i - 1][1]]
        size = sum(identity[-1] for _, identity in targets)
        if not confirm(f"\n  确认移至备份 {len(targets)} 个文件（{_human(size)}）？"):
            continue
        removed, failed, freed = delete_items(targets)
        had_failure |= bool(failed)
        print(
            f"\n  已移出 {removed} 个文件，共 {_human(freed)}"
            + (f"，{failed} 个失败" if failed else "")
        )
        try:
            input("\n  按回车继续（重新扫描）…")
        except (EOFError, KeyboardInterrupt):
            break
    return int(had_failure)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    argv = sys.argv[1:]
    if not argv:  # 无参数 → 交互面板
        return _interactive()

    parser = argparse.ArgumentParser(
        description="从 TeX 构建记录预览并备份清理编译产物"
    )
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--with-pdf", action="store_true")
    parser.add_argument("--area", default="all", choices=("all", *_AREAS))
    args = parser.parse_args(argv)
    do_write, assume_yes, with_pdf, area = (
        args.write,
        args.yes,
        args.with_pdf,
        args.area,
    )

    scan_root = WORKSPACE if area == "all" else (WORKSPACE / _AREAS[area])
    if not scan_root.is_dir():
        print(f"目录不存在：{scan_root}")
        return 1

    print(f"工作区：{WORKSPACE}")
    print(
        f"区域　：{area}"
        + ("（整个工作区）" if area == "all" else f" → {_AREAS[area]}")
    )
    print(
        f"模式　：{'移至备份' if do_write else '仅列出（加 --write 才移出）'}"
        + ("，含 PDF" if with_pdf else "，保留 PDF")
    )
    print()

    groups = _scan(scan_root, with_pdf)
    if not groups:
        return 0

    if not do_write:
        print("\n以上仅列出。加 --write 移至备份（不带参数运行则是交互面板）。")
        return 0

    targets = [it for _key, items in groups for it in items]
    panel = os.environ.get("TOOLBOX_CONFIRM") == "backup"
    if panel:
        print(
            "TOOLBOX_CONFIRM "
            + json.dumps(
                {"action": "backup", "files": [str(path) for path, _ in targets]}
            ),
            file=sys.stderr,
            flush=True,
        )
        assume_yes = False
    if (not assume_yes or len(targets) > 10) and not confirm(
        "\n确认把以上编译产物移到备份？"
    ):
        print("已取消。")
        return 3

    if panel:
        print()
        current = collect(scan_root, with_pdf)
        if dict(targets) != {
            item: identity for items in current.values() for item, identity in items
        }:
            print("确认期间清单发生变化，未移出文件。请重新核对。")
            return 1
    removed, failed, freed = delete_items(targets)
    print(
        f"\n完成：移出 {removed} 个文件，共 {_human(freed)}"
        + (f"，{failed} 个失败" if failed else "")
    )
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
