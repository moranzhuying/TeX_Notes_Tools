#!/usr/bin/env python3
"""build_single.py — 只读的单章隔离编译。

从书仓库 main.tex 的导言区与章级 \\input 清单生成一个临时的单章入口，
写到
tmp/build/single/<book>-<chapter>/<run>/main.tex，
再以书仓库根为工作目录调用 XeLaTeX。
不改动仓库内的任何文件，产物全部落在构建目录。

用法：
    python -X utf8 WorkingTools/tools/build_single/build_single.py Algebraic_Topology --list
    python -X utf8 WorkingTools/tools/build_single/build_single.py Algebraic_Topology --chapter 1_Coverings
    python -X utf8 WorkingTools/tools/build_single/build_single.py Algebra --chapter 1_Algebraic_Structure --passes 2
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import app_paths
from latex_build import run_passes

ROOT = app_paths.workspace().resolve()
_NOTES = ROOT / "Learning/LaTeXNotes"
_DEFAULT_ENGINE = r"C:\texlive\2025\bin\windows\xelatex.exe"

_INPUT_RE = re.compile(
    r"^\s*\\input\{(?:\./)?Content/([^/}]+)/index(?:\.tex)?\}\s*(?:%.*)?$"
)
_CHAPTER_RE = re.compile(r"^\s*\\chapter\*?\{.+\}\s*(?:%.*)?$")
_PART_RE = re.compile(r"^\s*\\part\*?\{.+\}\s*(?:%.*)?$")


def _active(line: str) -> bool:
    return bool(line.strip()) and not line.lstrip().startswith("%")


def parse_main(main_text: str):
    """返回 (preamble_lines, chapters)。
    chapter 项含 dir/head/no/line。
    """
    lines = main_text.splitlines()
    begin = next(
        (
            i
            for i, line in enumerate(lines)
            if line.strip().startswith("\\begin{document}")
        ),
        None,
    )
    if begin is None:
        raise SystemExit("main.tex 没有 \\begin{document}")
    preamble = lines[: begin + 1]
    chapters = []
    no = 0
    pending = None
    for raw in lines[begin + 1 :]:
        if not _active(raw):
            continue
        text = raw.strip()
        if text.startswith("\\appendix") or text.startswith("\\backmatter"):
            break
        if _PART_RE.match(raw):
            no = 0
            pending = None
            continue
        if _CHAPTER_RE.match(raw):
            pending = raw.rstrip()
            continue
        match = _INPUT_RE.match(raw)
        if match:
            no += 1
            chapters.append(
                {"dir": match.group(1), "head": pending, "no": no, "raw": raw.rstrip()}
            )
            pending = None
    return preamble, chapters


def _pick_chapter(chapters, query: str):
    text = query.strip()
    exact = [chapter for chapter in chapters if chapter["dir"] == text]
    if exact:
        return exact[0]
    hits = [chapter for chapter in chapters if text.lower() in chapter["dir"].lower()]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise SystemExit(f"未找到匹配「{text}」的章；用 --list 查看全部章目录。")
    dirs = ", ".join(hit["dir"] for hit in hits)
    raise SystemExit(f"「{text}」匹配到多章：{dirs}；请写完整的章目录名。")


def _build_wrapper(preamble, ch):
    out = list(preamble)
    out.append("\\mainmatter")
    out.append(f"\\setcounter{{chapter}}{{{ch['no'] - 1}}}")
    if ch["head"]:
        out.append(ch["head"])
    out.append(ch["raw"])
    out.append("\\end{document}")
    return "\n".join(out) + "\n"


def build(book, preamble, ch, engine=_DEFAULT_ENGINE, passes=2, output=None):
    book = pathlib.Path(book).resolve()
    build_root = (ROOT / "tmp/build").resolve()
    if not build_root.is_relative_to(ROOT) or build_root == ROOT:
        raise ValueError("构建根目录越界")
    slug = re.sub(r"[^a-z0-9]+", "-", (book.name + "-" + ch["dir"]).lower()).strip("-")[
        :64
    ]
    base = (pathlib.Path(output) if output else build_root / "single" / slug).resolve()
    if not base.is_relative_to(build_root) or base.is_relative_to(book):
        raise ValueError("输出父目录须位于工作区 tmp/build 且在书稿目录之外")
    if passes < 1:
        raise ValueError("编译遍数必须为正")
    base.mkdir(parents=True, exist_ok=True)
    out = pathlib.Path(tempfile.mkdtemp(prefix="run-", dir=base))
    wrapper = out / "main.tex"
    with wrapper.open("x", encoding="utf-8", newline="") as stream:
        stream.write(_build_wrapper(preamble, ch))
    report = {
        "schema_version": 1,
        "operation": "build-chapter",
        "book": book.name,
        "chapter": ch["dir"],
        "directory": str(out),
        "passes": [],
        "status": "error",
    }
    try:
        steps = run_passes(engine, wrapper, book, out, passes)
        report["passes"] = steps
        report["status"] = (
            "failed"
            if steps[-1]["errors"]
            else "passed" if passes >= 2 else "incomplete"
        )
    except (OSError, subprocess.SubprocessError) as exc:
        report["error"] = str(exc)
    with (out / "build-result.json").open("x", encoding="utf-8", newline="") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="只读的单章隔离编译（不修改仓库文件）")
    ap.add_argument("book", help="Learning/LaTeXNotes 下的书目录名，或书仓库的路径")
    ap.add_argument("--chapter", help="章目录名或唯一子串（Content 下一级目录）")
    ap.add_argument(
        "--list", action="store_true", help="只列出 main.tex 接入的章，不编译"
    )
    ap.add_argument("--passes", type=int, default=2, help="XeLaTeX 轮数（默认 2）")
    ap.add_argument("--engine", default=_DEFAULT_ENGINE, help="xelatex 可执行文件")
    ap.add_argument("--json", action="store_true", help="输出构建报告或章节清单")
    ap.add_argument("--out", help="输出目录（默认 tmp/build/single/<book>-<chapter>）")
    args = ap.parse_args()

    book = pathlib.Path(args.book)
    if not book.is_absolute():
        cand = _NOTES / args.book
        book = cand if cand.is_dir() else pathlib.Path(args.book).resolve()
    book = book.resolve()
    main_tex = book / "main.tex"
    if not main_tex.is_file():
        raise SystemExit(f"找不到 {main_tex}")

    preamble, chapters = parse_main(
        main_tex.read_text(encoding="utf-8", errors="replace")
    )
    if args.list:
        if args.json:
            print(json.dumps(chapters, ensure_ascii=False))
            return 0
        for chapter in chapters:
            print(f"{chapter['no']:>2}  {chapter['dir']}  {chapter['head'] or ''}")
        return 0
    if not args.chapter:
        raise SystemExit("需要 --chapter <章目录名>，或先用 --list 查看。")
    ch = _pick_chapter(chapters, args.chapter)

    try:
        result = build(book, preamble, ch, args.engine, args.passes, args.out)
    except (OSError, ValueError) as exc:
        result = {"status": "error", "error": str(exc), "passes": []}
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        label = {"passed": "通过", "incomplete": "预览，未完成两遍"}.get(
            result["status"], "失败"
        )
        print(f"{label}：{book.name} / {ch['dir']}（第 {ch['no']} 章）")
        if "error" in result:
            print(result["error"])
        for step in result["passes"]:
            print(
                f"  第 {step['number']} 遍：{step['log']}，缺字符 {step['missing_characters']}"
            )
            for line in step["errors"][:8]:
                print("  ", line)
            if not step["errors"]:
                print("  PDF：", step["pdf"])
    return int(result["status"] != "passed")


if __name__ == "__main__":
    sys.exit(main())
