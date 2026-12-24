#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_single.py — 只读的单章隔离编译。

从书仓库 main.tex 的导言区与章级 \\input 清单生成一个临时的单章入口，写到
tmp/build/single/<book>-<chapter>/main.tex，再以书仓库根为工作目录调用 XeLaTeX。
不改动仓库内的任何文件，产物全部落在构建目录。

用法：
    python -X utf8 WorkingTools/tools/build_single/build_single.py Algebraic_Topology --list
    python -X utf8 WorkingTools/tools/build_single/build_single.py Algebraic_Topology --chapter 1_Coverings
    python -X utf8 WorkingTools/tools/build_single/build_single.py Algebra --chapter 5_Algebraic_Structure --passes 2
"""
from __future__ import annotations

import argparse
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
NOTES = ROOT / "Learning/LaTeXNotes"
DEFAULT_ENGINE = r"C:\texlive\2025\bin\windows\xelatex.exe"

INPUT_RE = re.compile(r"^\s*\\input\{(?:\./)?Content/([^/}]+)/index(?:\.tex)?\}\s*(?:%.*)?$")
CHAPTER_RE = re.compile(r"^\s*\\chapter\*?\{.+\}\s*(?:%.*)?$")
PART_RE = re.compile(r"^\s*\\part\*?\{.+\}\s*(?:%.*)?$")


def active(line: str) -> bool:
    return bool(line.strip()) and not line.lstrip().startswith("%")


def parse_main(main_text: str):
    """返回 (preamble_lines, chapters)。chapter 项含 dir/head/no/line。"""
    lines = main_text.splitlines()
    begin = next((i for i, l in enumerate(lines) if l.strip().startswith("\\begin{document}")), None)
    if begin is None:
        raise SystemExit("main.tex 没有 \\begin{document}")
    preamble = lines[: begin + 1]
    chapters = []
    no = 0
    pending = None
    for raw in lines[begin + 1:]:
        if not active(raw):
            continue
        s = raw.strip()
        if s.startswith("\\appendix") or s.startswith("\\backmatter"):
            break
        if PART_RE.match(raw):
            no = 0
            pending = None
            continue
        if CHAPTER_RE.match(raw):
            pending = raw.rstrip()
            continue
        m = INPUT_RE.match(raw)
        if m:
            no += 1
            chapters.append({"dir": m.group(1), "head": pending, "no": no, "raw": raw.rstrip()})
            pending = None
    return preamble, chapters


def pick_chapter(chapters, query: str):
    q = query.strip()
    exact = [c for c in chapters if c["dir"] == q]
    if exact:
        return exact[0]
    hits = [c for c in chapters if q.lower() in c["dir"].lower()]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise SystemExit(f"未找到匹配「{q}」的章；用 --list 查看全部章目录。")
    dirs = ", ".join(c["dir"] for c in hits)
    raise SystemExit(f"「{q}」匹配到多章：{dirs}；请写完整的章目录名。")


def build_wrapper(preamble, ch):
    out = list(preamble)
    out.append("\\mainmatter")
    out.append(f"\\setcounter{{chapter}}{{{ch['no'] - 1}}}")
    if ch["head"]:
        out.append(ch["head"])
    out.append(ch["raw"])
    out.append("\\end{document}")
    return "\n".join(out) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="只读的单章隔离编译（不修改仓库文件）")
    ap.add_argument("book", help="Learning/LaTeXNotes 下的书目录名，或书仓库的路径")
    ap.add_argument("--chapter", help="章目录名或唯一子串（Content 下一级目录）")
    ap.add_argument("--list", action="store_true", help="只列出 main.tex 接入的章，不编译")
    ap.add_argument("--passes", type=int, default=2, help="XeLaTeX 轮数（默认 2）")
    ap.add_argument("--engine", default=DEFAULT_ENGINE, help="xelatex 可执行文件")
    ap.add_argument("--out", help="输出目录（默认 tmp/build/single/<book>-<chapter>）")
    args = ap.parse_args()

    book = pathlib.Path(args.book)
    if not book.is_absolute():
        cand = NOTES / args.book
        book = cand if cand.is_dir() else pathlib.Path(args.book).resolve()
    book = book.resolve()
    main_tex = book / "main.tex"
    if not main_tex.is_file():
        raise SystemExit(f"找不到 {main_tex}")

    preamble, chapters = parse_main(main_tex.read_text(encoding="utf-8", errors="replace"))
    if args.list:
        for c in chapters:
            print(f"{c['no']:>2}  {c['dir']}  {c['head'] or ''}")
        return 0
    if not args.chapter:
        raise SystemExit("需要 --chapter <章目录名>，或先用 --list 查看。")
    ch = pick_chapter(chapters, args.chapter)

    if args.out:
        outdir = pathlib.Path(args.out).resolve()
    else:
        slug = re.sub(r"[^A-Za-z0-9_.-]+", "_", ch["dir"])[:48]
        outdir = ROOT / "tmp" / "build" / "single" / f"{book.name}-{slug}"
    outdir.mkdir(parents=True, exist_ok=True)
    wrapper = outdir / "main.tex"
    wrapper.write_text(build_wrapper(preamble, ch), encoding="utf-8", newline="\n")

    for p in range(1, max(1, args.passes) + 1):
        proc = subprocess.run(
            [args.engine, "-interaction=nonstopmode", "-output-directory=" + str(outdir), str(wrapper)],
            cwd=str(book), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        if proc.returncode not in (0, 1):
            print(proc.stdout.decode("utf-8", errors="replace")[-2000:])
    log = outdir / "main.log"
    pdf = outdir / "main.pdf"
    errs = []
    if log.is_file():
        errs = [l for l in log.read_text(encoding="utf-8", errors="replace").splitlines() if l.startswith("!")]
    missing = 0
    if log.is_file():
        missing = log.read_text(encoding="utf-8", errors="replace").count("Missing character")
    ok = pdf.is_file() and not errs
    print(f"{'通过' if ok else '失败'}：{book.name} / {ch['dir']}（第 {ch['no']} 章）")
    print(f"  入口：{wrapper}")
    print(f"  PDF：{pdf if pdf.is_file() else '（未生成）'}")
    print(f"  日志：! 行 {len(errs)}，缺字符 {missing}")
    for l in errs[:8]:
        print("   ", l)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
