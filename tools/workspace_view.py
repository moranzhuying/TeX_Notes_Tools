"""只读的项目清单、公共导言区比较与源码搜索。"""

from __future__ import annotations

import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter

import app_paths
from preamble_sync import preamble_sync as styles
from repository_status import describe, has_git_entry

_AREAS = {
    "笔记": "Learning/LaTeXNotes",
    "模板": "Learning/LaTeXTemplate",
    "学校": "School",
    "工作与教学": "Work",
}
_KINDS = {"terms", "symbols", "definition", "theorem", "proof", "source"}
_MARKER = re.compile(
    r"\\begin\s*\{(definition|theorem|lemma|proposition|corollary|proof|"
    r"axiom|metatheorem|criteria|hypothesis)\*?\}"
)
_SYMBOL = re.compile(
    r"\\(?:[a-zA-Z]*command|DeclareMathOperator|def|let|providecommand|"
    r"DeclarePairedDelimiter|[A-Za-z]*DocumentCommand)\*?\s*\{?\\"
)
_GROUPS = {
    "definition": {"definition", "axiom", "hypothesis"},
    "theorem": {
        "theorem",
        "lemma",
        "proposition",
        "corollary",
        "metatheorem",
        "criteria",
    },
    "proof": {"proof"},
}


def _children(folder):
    if folder.is_dir():
        for path in sorted(folder.iterdir()):
            if (
                path.is_dir()
                and not path.name.startswith((".", "_"))
                and path.resolve() == path
                and path.name not in {"node_modules", "__pycache__"}
            ):
                yield path


def _books(root):
    return [
        path
        for path in _children(root / _AREAS["笔记"])
        if any(path.glob("*_Content.md"))
    ]


def _projects(root):
    for kind, name in _AREAS.items():
        folder = root / name
        if folder.resolve() != folder:
            continue
        for path in _children(folder):
            if (
                kind == "笔记"
                and not any(path.glob("*_Content.md"))
                and not has_git_entry(path)
            ):
                continue
            yield kind, path
            if kind in {"学校", "工作与教学", "模板"} and not has_git_entry(path):
                for child in _children(path):
                    if (
                        has_git_entry(child)
                        or (child / "main.tex").is_file()
                        or (child / "README.md").is_file()
                    ):
                        yield kind, child
    for folder in ("WorkingTools", "Learning/Archive"):
        path = root / folder
        if path.is_dir() and path.resolve() == path:
            yield ("工具" if folder == "WorkingTools" else "归档"), path


def _style_report(root):
    try:
        source = styles.hashes(styles.inventory(styles.safe_path(root, styles.SOURCE)))
    except (OSError, styles.Conflict) as exc:
        return {"error": str(exc), "targets": {}}
    targets = {}
    for target in styles.TARGETS:
        try:
            files = styles.hashes(styles.inventory(styles.safe_path(root, target)))
            names = set(source) | set(files)
            changes = [
                {
                    "file": name,
                    "change": (
                        "额外"
                        if name not in source
                        else "缺少" if name not in files else "不同"
                    ),
                }
                for name in sorted(names)
                if files.get(name) != source.get(name)
            ]
            targets[target.parent.name] = {"changes": changes, "files": len(files)}
        except (OSError, styles.Conflict) as exc:
            targets[target.parent.name] = {"error": str(exc)}
    return {
        "source": styles.SOURCE.as_posix(),
        "files": len(source),
        "targets": targets,
    }


def snapshot(root=None):
    root = (root or app_paths.workspace()).resolve()

    def inspect(item):
        group, folder = item
        row = (
            describe(folder) if has_git_entry(folder) else {"status": "not-repository"}
        )
        row.update(
            group=group, name=folder.name, path=folder.relative_to(root).as_posix()
        )
        return row

    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(inspect, _projects(root)))
    return {
        "schema_version": 1,
        "projects": rows,
        "books": [book.name for book in _books(root)],
        "styles": _style_report(root),
        "missing": [value for value in _AREAS.values() if not (root / value).is_dir()],
    }


def _files(folder, kind):
    if kind == "terms":
        yield folder / "GLOSSARY.md"
    elif kind == "symbols":
        yield folder / "preamble/macros.tex"
    else:
        yield from sorted((folder / "Content").rglob("*.tex"))
        if kind == "source":
            for name in ("Source.md", "*_Content.md", "Materials/**/record.md"):
                yield from sorted(folder.glob(name))


def _excerpts(lines, kind):
    in_table = False
    for number, text in enumerate(lines, 1):
        if kind == "terms":
            if not text.strip().startswith("|"):
                in_table = False
            if "中译" in text and ("英文" in text or "法文" in text):
                in_table = True
                continue
            if not in_table or not re.search(r"[\w\u4e00-\u9fff]", text):
                continue
        elif kind == "symbols":
            if not _SYMBOL.search(text.split("%", 1)[0]):
                continue
        elif kind in _GROUPS:
            match = _MARKER.search(text.split("%", 1)[0])
            if not match or match[1] not in _GROUPS[kind]:
                continue
            block = [text]
            for extra in lines[number : number + 5]:
                if _MARKER.search(extra) or r"\end{" in extra:
                    break
                block.append(extra)
            text = " ".join(block)
        elif not text.strip():
            continue
        yield number, text.strip()


def search(text="", kind="", book="", root=None):
    root = (root or app_paths.workspace()).resolve()
    start = perf_counter()
    kind = kind or "terms"
    selected = [item for item in _books(root) if not book or book == item.name]
    if not selected or kind not in _KINDS or len(text) > 200:
        return {"error": "书名、范围或查询长度无效", "results": []}
    words = (text if kind == "symbols" else text.casefold()).split()
    if not words and kind == "source":
        return {"error": "原书与正文检索需要关键词", "results": []}
    results, errors = [], []
    scanned = total = 0
    counts = {}
    for folder in selected:
        hits = 0
        for path in _files(folder, kind):
            try:
                if path.resolve() != path or not path.is_file():
                    errors.append(path.relative_to(root).as_posix())
                    continue
                lines = path.read_text(encoding="utf-8-sig").splitlines()
                scanned += 1
            except (UnicodeError, OSError):
                errors.append(path.relative_to(root).as_posix())
                continue
            for line, excerpt in _excerpts(lines, kind):
                folded = excerpt if kind == "symbols" else excerpt.casefold()
                if not all(word in folded for word in words):
                    continue
                hits += 1
                total += 1
                if hits <= (150 if book else 15):
                    pos = max(0, folded.find(words[0]) - 80) if words else 0
                    results.append(
                        {
                            "book": folder.name,
                            "path": path.relative_to(root).as_posix(),
                            "line": line,
                            "text": excerpt[pos : pos + 350],
                        }
                    )
        counts[folder.name] = hits
    return {
        "results": results,
        "scanned": scanned,
        "total": total,
        "counts": counts,
        "errors": errors,
        "seconds": round(perf_counter() - start, 3),
    }


def render():
    return Path(__file__).with_name("workspace.html").read_text(encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="工作区只读清单与跨书检索")
    parser.add_argument("--kind", choices=sorted(_KINDS))
    parser.add_argument("--query", default="")
    parser.add_argument("--book", default="")
    args = parser.parse_args()
    value = search(args.query, args.kind, args.book) if args.kind else snapshot()
    print(json.dumps(value, ensure_ascii=False, indent=2))
    return int(bool(value.get("error") or value.get("errors") or value.get("missing")))


if __name__ == "__main__":
    sys.exit(main())
