#!/usr/bin/env python3
"""repo_check.py — 仓库体检。

把「仓库规范」变成可自动核查项，避免每次搬家 / 改名 /
复制模板后靠肉眼盯：

1. `.gitignore` / `.gitattributes` 是否存在；
2. 有没有**被跟踪**的编译产物（这类文件一旦入库，日后的 diff
   会被淹没）；
3. 有没有被跟踪的 `__pycache__`、本机配置文件（`*.conf`、`.cwl_source`、
   `.sensitive-words.txt`）、运行档案（`*_extract.json` /
   `notes_tree.json` /
   `progress_marks.json`）；
4. 是否有未提交改动、是否配置了远程。

只做只读检查，不改动任何文件。

    python repo_check.py              # 巡检全部区域
    python repo_check.py --area notes # 只查笔记区：notes / template / tools / all
"""

import json
import re
import sys
from pathlib import Path

_TOOL_DIR = Path(__file__).resolve().parent  # <程序目录>/tools/repo-check/
_TOOLS_DIR = _TOOL_DIR.parent  # <程序目录>/tools/
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app_paths  # noqa: E402
from app_paths import workspace as _workspace  # noqa: E402 —— 路径见 app_paths
from repository_status import (
    describe,
    git_read,
    repository_candidates,
    repository_zones,
)  # noqa: E402

_WORKSPACE = _workspace()  # 工作区根
_MANAGER_CONF = app_paths.conf_file("manager", "manager.conf")

_AREAS = {
    "notes": "Learning/LaTeXNotes",
    "template": "Learning/LaTeXTemplate",
    "tools": "WorkingTools",
}

# 不该进版本控制的编译产物（与 clean_aux.AUX_EXT 保持同一份清单）
_AUX_PAT = (
    r".*\.(aux|log|out|toc|lof|lot|fls|fdb_latexmk|synctex|synctex\.gz|xdv|listing"
    r"|nav|snm|vrb|bbl|blg|dvi|idx|ind|ilg|run\.xml)$"
    # 编译中被占用的 synctex 会带 (busy) 后缀，扩展名匹配不到它
    r"|.*\.synctex\([a-z]+\)$"
)
# 不该进版本控制的本机 / 运行档案
_LOCAL_PAT = r".*(\.conf$|\.cwl_source$|\.sensitive-words\.txt$|_extract\.json$|notes_tree\.json$|progress_marks\.json$|__pycache__)"


def _read_conf(path):
    mapping = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("#") or "=" not in line:
                continue
            k, text = line.split("=", 1)
            mapping[k.strip()] = text.strip()
    return mapping


def _all_repos(area):
    cfg = _read_conf(_MANAGER_CONF)
    if area == "all":
        return [
            (label, candidate)
            for label, base in repository_zones(
                _WORKSPACE, cfg.get("root"), app_paths.APP_DIR
            )
            for candidate in repository_candidates(base, include_self=True)
        ]
    if area == "notes":
        notes = cfg.get("root", "")
        root = Path(notes) if notes else _WORKSPACE / _AREAS["notes"]
    else:
        root = _WORKSPACE / _AREAS[area]
    return [
        ("", candidate) for candidate in repository_candidates(root, include_self=True)
    ]


def _check_repo(data, snapshot=None):
    """返回（问题列表，提示列表）。"""
    issues, notes = [], []
    if snapshot is None:
        snapshot = describe(data)
    notes.append("FETCH_HEAD 记录时间 " + (snapshot.get("last_fetch") or "未知"))
    if snapshot["dirty"] is None:
        return [f"无法读取仓库状态（{snapshot['diagnostic']}）"], notes

    for item in (".gitignore", ".gitattributes"):
        if not (data / item).is_file():
            issues.append(f"缺少 {item}")

    tracked = git_read(data, "ls-files", "-z")
    if tracked is None or tracked.returncode:
        issues.append("无法读取 git 索引")
        return issues, notes

    files = sorted({name for name in tracked.stdout.split("\0") if name})
    aux = [file for file in files if re.match(_AUX_PAT, file)]
    local = [file for file in files if re.match(_LOCAL_PAT, file)]

    if aux:
        issues.append(
            f"编译产物被跟踪（{len(aux)} 个）：{', '.join(aux[:3])}"
            + (" …" if len(aux) > 3 else "")
        )
    if local:
        issues.append(
            f"本机/运行文件被跟踪（{len(local)} 个）：{', '.join(local[:3])}"
            + (" …" if len(local) > 3 else "")
        )

    changed_count = snapshot["changed_count"]
    if changed_count:
        notes.append(f"{changed_count} 项未提交改动")

    if snapshot["sync_status"] == "no-upstream":
        notes.append("未配置上游")
    elif snapshot["upstream"]:
        ahead, behind = snapshot["ahead"], snapshot["behind"]
        if ahead is None:
            notes.append(f"上游 {snapshot['upstream']} 的领先/落后状态不可用")
        elif ahead or behind:
            notes.append(f"相对上游本地跟踪引用领先 {ahead}，落后 {behind}")

    return issues, notes


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    argv = sys.argv[1:]
    as_json = "--json" in argv
    area = "all"
    if "--area" in argv:
        i = argv.index("--area")
        if i + 1 < len(argv):
            area = argv[i + 1]
    if area not in ("all", *_AREAS):
        print(
            json.dumps({"error": "unknown area", "repositories": []})
            if as_json
            else f"未知区域：{area}（可选 all / {' / '.join(_AREAS)}）"
        )
        return 1

    if as_json:
        records = []
        for label, path in _all_repos(area):
            snapshot = describe(path)
            issues, notes = _check_repo(path, snapshot)
            records.append(
                dict(
                    snapshot,
                    area=label or area,
                    name=path.name,
                    issues=issues,
                    notes=notes,
                )
            )
        print(
            json.dumps(
                {"workspace": str(_WORKSPACE), "area": area, "repositories": records},
                ensure_ascii=False,
            )
        )
        return int(not records or any(record["issues"] for record in records))
    print(f"工作区：{_WORKSPACE}")
    print(f"区域　：{area}\n")

    repos = _all_repos(area)
    if not repos:
        print("没有找到仓库。")
        return 1

    bad = 0
    for label, path in repos:
        issues, notes = _check_repo(path)
        head = f"  [{label}] {path.name}" if label else f"  {path.name}"
        if issues:
            bad += 1
            print(f"{head}  ! {len(issues)} 项问题")
            for x in issues:
                print(f"      × {x}")
        else:
            print(f"{head}  √ 规范检查通过")
        for x in notes:
            print(f"      · {x}")

    print()
    if bad == 0:
        print(f"巡检 {len(repos)} 个仓库：全部通过。")
    else:
        print(f"巡检 {len(repos)} 个仓库：{bad} 个存在问题。")
    return int(bool(bad))


if __name__ == "__main__":
    sys.exit(main())
