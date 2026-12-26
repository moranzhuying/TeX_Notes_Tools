#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""roundtrip_check.py — 用现有笔记验证「笔记 → 大纲 → 资料编号」对得上。

做法：从每本书的 `main.tex` / `index.tex` 链导出大纲（`outline_tool.export_note`），
再按同一份大纲算一遍资料编号（`materials.entries_from_outline`），与仓库里现有的
`Materials/*/record.md` 逐条比对。比对的是编号与 TeX 路径，不看标题文字。

导出路径为 …/1_X.tex、实际唯一入口为 …/1_X/index.tex 时，单列为目录型目。
有效的独立节级/附录级记录及有标记的原书栏目占位单列，其余差异使检查失败。

用法：
    python roundtrip_check.py             # 全部书，只打汇总
    python roundtrip_check.py Algebra -v  # 单本，列差异
"""
import contextlib
import io
import re
import sys
import tempfile
from pathlib import Path, PurePosixPath

TOOL_DIR = Path(__file__).resolve().parent
TOOLS_DIR = TOOL_DIR.parent
sys.path.insert(0, str(TOOLS_DIR))
sys.path.insert(0, str(TOOL_DIR))
sys.path.insert(0, str(TOOLS_DIR / "outline_tool"))

from app_paths import workspace as _workspace  # noqa: E402
import new_note as nn                          # noqa: E402
import materials as mt                         # noqa: E402
import outline_tool as ot                      # noqa: E402

CONTAINER_CODE = re.compile(r"(?:C\d{2}/[SA]|A)\d{2}")
SOURCE_ONLY_APPENDIX = "（无，原书附录类栏目，不进 Content）"


def check_book(book):
    """返回 (导出条目, 台账条目, 差异统计)。导出失败时抛异常，由调用方打印。"""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):                 # export_note 会打印进度
        tree, levels, _warn, direct = ot.export_note(book)
        md = ot.render_md(tree, levels, name=book.name, direct=direct)
        meta, tree2, levels2 = nn.read_outline_file(_write_temp(book.name, md))
        entries = mt.entries_from_outline(tree2, levels2)
    got = {e["code"]: e["tex"] for e in entries}
    have = {rel: tex for rel, _c, _k, _n, tex in mt.scan_existing(book / "Materials")}
    same = [k for k in got if have.get(k) == got[k]]
    diff = [(k, got[k], have[k]) for k in got if k in have and have[k] != got[k]]
    missing = [k for k in got if k not in have]
    extra = [k for k in have if k not in got]
    return got, have, same, diff, missing, extra


def _write_temp(name, text):
    """每次在独立构建目录写入大纲，验证 md 的写出与解析闭环。"""
    out = _workspace() / "tmp" / "build"
    out.mkdir(parents=True, exist_ok=True)
    p = Path(tempfile.mkdtemp(prefix="roundtrip-", dir=out)) / f"{name}.md"
    p.write_text(text, encoding="utf-8", newline="")
    return p


def report_book(book, comparison, verbose):
    """输出分项结论。返回本书是否存在结构错误。"""
    got, have, same, diff, missing, extra = comparison
    variants = []
    mismatches = []
    for code, outline, ledger in diff:
        if (outline.endswith(".tex") and ledger == outline[:-4] + "/index.tex"
                and (book / ledger).is_file() and not (book / outline).exists()):
            variants.append((code, outline, ledger))
        else:
            mismatches.append((code, outline, ledger))

    containers = []
    source_only = []
    unexpected = []
    for code in extra:
        tex = have[code]
        path = PurePosixPath(tex)
        if not CONTAINER_CODE.fullmatch(code):
            unexpected.append(code)
        elif code.split("/")[-1].startswith("A") and tex == SOURCE_ONLY_APPENDIX:
            source_only.append(code)
        elif (path.parts[:1] == ("Content",) and ".." not in path.parts
              and path.name == "index.tex" and (book / path).is_file()):
            containers.append(code)
        else:
            unexpected.append(code)

    absent = [code for code in same if not (book / got[code]).is_file()]
    print(f"{book.name}：编号 {len(got)} / 台账 {len(have)}；"
          f"同路径存在 {len(same) - len(absent)}，目录型目 {len(variants)}，"
          f"节或附录级台账 {len(containers)}，原书栏目占位 {len(source_only)}；"
          f"路径不同 {len(mismatches)}，同路径缺文件 {len(absent)}，"
          f"无对应台账 {len(missing)}，意外台账 {len(unexpected)}")
    if verbose:
        for label, entries in (("目录型入口", variants), ("路径不同", mismatches)):
            for code, outline, ledger in entries:
                print(f"    [{label}] {code}\n      导出 {outline}\n      台账 {ledger}")
        for label, entries, paths in (
            ("同路径缺文件", absent, got),
            ("无对应台账", missing, got),
            ("节或附录级台账", containers, have),
            ("原书栏目占位", source_only, have),
            ("意外台账", unexpected, have),
        ):
            for code in entries:
                print(f"    [{label}] {code}（{paths[code]}）")
    return bool(missing or unexpected or absent or mismatches or not (got or have))


def main(argv):
    verbose = "-v" in argv or "--verbose" in argv
    only = [a for a in argv if not a.startswith("-")]
    root = _workspace() / "Learning/LaTeXNotes"
    if not root.is_dir():
        print(f"✗ 找不到笔记根目录：{root}")
        return 1

    bad = 0
    checked = set()
    for book in sorted(p for p in root.iterdir()
                       if (p / "main.tex").is_file() and (p / "Materials").is_dir()):
        if only and book.name not in only:
            continue
        checked.add(book.name)
        try:
            comparison = check_book(book)
        except Exception as e:                       # noqa: BLE001 一本书失败不该拖垮全批
            print(f"{book.name}: 导出失败 {type(e).__name__}: {e}")
            bad += 1
            continue
        if report_book(book, comparison, verbose):
            bad += 1
    unknown = sorted(set(only) - checked)
    if unknown or not checked:
        print("未检查到指定笔记：" + "、".join(unknown or ["无可检查笔记"]))
        return 2
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
