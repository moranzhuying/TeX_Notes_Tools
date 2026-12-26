#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""roundtrip_check.py — 用现有笔记验证「笔记 → 大纲 → 资料编号」对得上。

做法：从每本书的 `main.tex` / `index.tex` 链导出大纲（`outline_tool.export_note`），
再按同一份大纲算一遍资料编号（`materials.entries_from_outline`），与仓库里现有的
`Materials/*/record.md` 逐条比对。比对的是编号与 TeX 路径，不看标题文字。

三类差异的含义：

    台账多 S##      已有节级 record.md（规范允许、默认不建），不是缺件
    路径不同        书写成了「目即目录」（`…/1_X/index.tex`），导出按「目即文件」记
    编号全错位      Content 的层级语义与 Materials 编号本来就不同源（如按「编-章」
                    组织的书），属于该书自身的历史差异，不能靠工具猜

用法：
    python roundtrip_check.py             # 全部书，只打汇总
    python roundtrip_check.py Algebra -v  # 单本，列差异
"""
import contextlib
import io
import sys
import tempfile
from pathlib import Path

TOOL_DIR = Path(__file__).resolve().parent
TOOLS_DIR = TOOL_DIR.parent
sys.path.insert(0, str(TOOLS_DIR))
sys.path.insert(0, str(TOOL_DIR))
sys.path.insert(0, str(TOOLS_DIR / "outline_tool"))

from app_paths import workspace as _workspace  # noqa: E402
import new_note as nn                          # noqa: E402
import materials as mt                         # noqa: E402
import outline_tool as ot                      # noqa: E402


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
            got, have, same, diff, missing, extra = check_book(book)
        except Exception as e:                       # noqa: BLE001 一本书失败不该拖垮全批
            print(f"{book.name}: 导出失败 {type(e).__name__}: {e}")
            bad += 1
            continue
        flag = "" if not missing else f"  ← 导出多出 {len(missing)} 条"
        variants = [k for k, a, b in diff if a.endswith(".tex") and b == a[:-4] + "/index.tex"
                    and (book / b).is_file() and not (book / a).exists()]
        extra_items = [k for k in extra if "/N" in k]
        absent = [k for k in same if not (book / got[k]).is_file()]
        if missing or extra_items or absent or len(variants) != len(diff) or not (got or have):
            bad += 1
        print(f"{book.name}：编号 {len(got)} / 台账 {len(have)}；"
              f"一致 {len(same)}，路径不同 {len(diff)}，台账多 {len(extra)}"
              f"（其中目级 {len(extra_items)}），目录型目 {len(variants)}，同路径缺文件 {len(absent)}{flag}")
        if not verbose:
            continue
        for k, a, b in diff[:5]:
            print(f"    ≠ {k}\n      导出 {a}\n      台账 {b}")
        for k in missing[:5]:
            print(f"    - {k}（导出有 {got[k]}，台账无）")
        for k in extra[:5]:
            print(f"    + {k}（台账有 {have[k]}，导出无）")
    unknown = sorted(set(only) - checked)
    if unknown or not checked:
        print("未检查到指定笔记：" + "、".join(unknown or ["无可检查笔记"]))
        return 2
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
