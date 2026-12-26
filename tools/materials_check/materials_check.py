#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""materials_check.py — 素材（按目切图）的收口核对

把「页图是否切对、是否存在」这一层的检查固化。五种检查，互不替代：

1. `manifest`  图数 = `cuts.json` 的 segs 段数；台账 `PDF 页序号` = segs 首末页；
               `印刷页码` = 按该目首末页与台账偏移复算。这一项只保证库内自洽。
2. `toc`       `TOC.md` 的目表与 `Materials/C*/S*/N*` 的目集合逐节比对，
               报「TOC 有磁盘无」与「磁盘有 TOC 无」。后者多是 TOC 漏列每节最后几个 no.
               或把附录编成了节，要落到书上原页判，不能只看目录。
3. `heads`     逐目取起点页的页眉/页脚 **印出的页码**，与台账 `印刷页码` 比。
               这是页码偏移的独立证据（台账两列相减不算证据）。
4. `disk`      把 `slice_from_pages.py --all --dump` 的干跑结果与磁盘 `cuts.json`
               逐目比 `(start.page, start.y, segs)`。差异要逐条看是「边界多两行」
               还是「整页缺失」——后者判图发现不了。
5. `fresh`     `check-<书>.json` 的判词指纹是否等于当前图；不等说明图改过、结论过期。

用法：
    python -X utf8 WorkingTools/tools/materials_check/materials_check.py --all
    python -X utf8 WorkingTools/tools/materials_check/materials_check.py --book Algebra --heads
    python -X utf8 WorkingTools/tools/materials_check/materials_check.py --book Algebra --disk tmp/out/x.jsonl

口径（三次踩坑换来的）：
  · 页码读数不能用固定 clip 取：英文书把页码印在版心末行之后，法文书把页眉与正文首行
    并进同一个 OCR 块。一律整页取行、按 y 排序，只看顶部 3 行与底部 4 行。
  · 节扉页与卷首页不印页码，读不到不是失败；判定偏移要靠同章有页码的页。
  · 读数与台账不一致先看差值：差 20 以上多是读到命题号、节号、段落号；
    差 1–3 才可能是真偏移差，要打开原页看。
  · 附录目录（`C*/A*/`）不在 `C*/S*/` 的 glob 里，统计「缺 cuts」时要把这层口径分开。
"""
from __future__ import annotations

import argparse
import contextlib
import io
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app_paths


class Unavailable(Exception):
    """A requested check lacks its inputs."""


ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8,
         "IX": 9, "X": 10, "XI": 11, "XII": 12, "XIII": 13, "XIV": 14, "XV": 15,
         "XVI": 16, "XVII": 17, "XVIII": 18, "XIX": 19, "XX": 20}

#: 无章的书（`Fascicule de résultats` 一类）：§ 段落 → 素材入口号。
CHAPTERLESS = {
    "Differential_and_Analytic_Manifolds": [(1, 7, 1), (8, 15, 2)],
}


# ---------------------------------------------------------------- 公共


def default_ebook(root: Path) -> Path:
    """电子书根：优先 `<工作区旁>/电子书/00_Bourbaki`，其次 `<工作区旁>/电子书`。

    `record.md` 的「来源PDF」是相对这一层的路径（`原版法文/…`、`英译本/…`），
    两种布局都试一次，找不到时由调用方提示用 `--ebook-root` 指定。
    """
    for cand in (root.parent / "电子书" / "00_Bourbaki", root.parent / "电子书"):
        if cand.is_dir():
            return cand
    return root.parent / "电子书"


def books_of(root: Path) -> list[str]:
    """`Learning/LaTeXNotes/` 下带 `Materials/` 的书目录名。"""
    notes = root / "Learning/LaTeXNotes"
    if not notes.is_dir():
        return []
    return sorted(p.name for p in notes.iterdir()
                  if p.is_dir() and (p / "Materials").is_dir())


def cnum(s: str) -> int | None:
    s = s.strip().upper()
    if s.isdigit():
        return int(s)
    return ROMAN.get(s)


def parse_span(text: str):
    """台账页号 → (章号或 None, 首, 末)。`III.32-III.35` / `242-244` / `15`。"""
    s = text.strip()
    m = re.fullmatch(r"([IVX]+)\.(\d{1,3})\s*[-–]\s*(?:([IVX]+)\.)?(\d{1,3})", s)
    if m:
        return cnum(m.group(1)), int(m.group(2)), int(m.group(4))
    m = re.fullmatch(r"(\d{1,3})\s*[-–]\s*(\d{1,3})", s)
    if m:
        return None, int(m.group(1)), int(m.group(2))
    m = re.fullmatch(r"([IVX]+)\.(\d{1,3})", s)
    if m:
        return cnum(m.group(1)), int(m.group(2)), int(m.group(2))
    m = re.fullmatch(r"(\d{1,3})", s)
    if m:
        return None, int(m.group(1)), int(m.group(1))
    return None, None, None


def field(record: Path, name: str) -> str:
    if not record.exists():
        return ""
    m = re.search(rf"^- {name}：(.+)$", record.read_text(encoding="utf-8"), re.M)
    return m.group(1).strip() if m else ""


def units_of_book(base: Path):
    """逐目产出 (节, 目, cuts 单元, 目录路径)。只扫 `C*/S*/`。"""
    for cj in sorted(base.glob("C*/S*/cuts.json")):
        sec = cj.parent.relative_to(base).as_posix()
        for name, u in sorted(json.loads(cj.read_text(encoding="utf-8"))["units"].items()):
            yield sec, name, u, cj.parent / name


# ---------------------------------------------------------------- 1. manifest


def check_manifest(book: str, base: Path) -> list[str]:
    bad, tot_img, tot_seg = [], 0, 0
    checked = 0
    for sec, name, u, nd in units_of_book(base):
        checked += 1
        rec = nd / "record.md"
        segs = u.get("segs") or []
        imgs = sorted((nd / "images").glob("*.png")) if (nd / "images").is_dir() else []
        tot_img += len(imgs)
        tot_seg += len(segs)
        if not segs:
            bad.append(f"{sec}/{name} 无 segs")
            continue
        if len(imgs) != len(segs):
            bad.append(f"{sec}/{name} 图 {len(imgs)} != segs {len(segs)}")
        pdf = parse_span(field(rec, "PDF 页序号"))
        pr = parse_span(field(rec, "印刷页码"))
        p0, p1 = segs[0][0], segs[-1][0]
        if pdf[1] and (p0, p1) != (pdf[1], pdf[2]):
            bad.append(f"{sec}/{name} 台账 PDF {pdf[1]}-{pdf[2]} != segs {p0}-{p1}")
        if pr[1] and pdf[1]:
            off = pdf[1] - pr[1]
            want = (p0 - off, p1 - off)
            if want != (pr[1], pr[2]):
                bad.append(f"{sec}/{name} 印刷页 {pr[1]}-{pr[2]} != 复算 {want[0]}-{want[1]}")
    if not checked:
        raise Unavailable("没有可核对的 cuts 单元")
    print(f"[manifest] {book}: 图 {tot_img} 张，segs {tot_seg} 段，问题 {len(bad)} 条")
    for b in bad[:20]:
        print("   ", b)
    return bad


# ---------------------------------------------------------------- 2. toc


# 原书的 Examples 组首与第一例共用一目，后续例分别编号。
TOC_EXAMPLE_GROUPS = {("Integral_Theory", 7, 3): 3}
TOC_ITEM = re.compile(r"\*?\s*(?:(\d{1,2})\.)?(\d{1,2})")

# 项目 TOC.md 仅收正文。下列编号附录用 S 目录承载，须单独与原书目录核对。
# 李群英译本 IV–VI 册 PDF p7；VII–IX 册 PDF p6、p10。
NUMBERED_APPENDICES = {
    "Lie_Groups_and_Lie_Algebras": {
        (4, 3): (3, "Appendix. Graphs"),
        (7, 6): (2, "Appendix I - Polynomial maps and Zariski topology"),
        (9, 10): (3, "Appendix I - Structure of compact groups"),
        (9, 11): (2, "Appendix II - Representations of real, complex or quaternionic type"),
    },
}


def toc_units(book: str, notes: Path) -> dict[tuple[int, int, int], str]:
    """TOC 目表 → {(C, S, N): 标题}。

    多册书的章号在册内重置，素材的 C 号全局递增：按「册内序号」累计
    （`C = 前面各册章数 + 本章号 - 本册起始章号 + 1`）。
    """
    toc = notes / book / "TOC.md"
    out: dict[tuple[int, int, int], str] = {}
    if not toc.exists():
        return out
    base = 0
    first = None
    ch = 0
    max_ch = 0
    sec = 0
    in_table = False
    examples_start = None
    for line in toc.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if re.match(r"^##\s+册[:：]", s):
            base += max_ch
            max_ch, ch, sec, in_table, first = 0, 0, 0, False, None
            continue
        m = re.match(r"^###\s+第\s*([IVXLC0-9]+)\s*章", s)
        if m:
            ch = cnum(m.group(1)) or 0
            if first is None:
                first = ch
            max_ch = max(max_ch, ch - first + 1)
            sec, in_table = 0, False
            continue
        m = re.match(r"^#{3,4}\s+§\s*(\d+)\s*[.．]?\s*(.*)$", s)
        if m:
            sec = int(m.group(1))
            in_table = False
            continue
        if re.match(r"^\|\s*目\s*\|\s*标题\s*\|", s):
            in_table = True
            examples_start = None
            continue
        if not in_table:
            continue
        if not s.startswith("|"):
            in_table = False
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 2 or set(cells[0]) <= set("-: "):
            continue
        num, title = cells[0], cells[1]
        item = TOC_ITEM.fullmatch(num)
        if item is None:
            continue
        sec_use = int(item[1]) if item[1] else sec
        n2 = int(item[2])
        if book in CHAPTERLESS:
            c = next((c for lo, hi, c in CHAPTERLESS[book] if lo <= sec_use <= hi), None)
            if c is None:
                continue
            lo = next(lo for lo, hi, cc in CHAPTERLESS[book] if cc == c)
            c_use, s_use = c, sec_use - lo + 1
        else:
            c_use, s_use = base + (ch - (first or 1) + 1), sec_use
        if not c_use or not s_use:
            continue
        if examples_start is not None and not item[1]:
            # 保留子目原号的间隔，目录漏列某例时不向前补号。
            n2 = examples_start + n2 - 1
        elif title.casefold() == "examples" and n2 == TOC_EXAMPLE_GROUPS.get((book, c_use, s_use)):
            examples_start = n2
            continue
        out[(c_use, s_use, n2)] = title
    return out


def disk_units(base: Path) -> dict[tuple[int, int, int], str]:
    out = {}
    for d in base.glob("C*/S*/N*"):
        m1 = re.fullmatch(r"C(\d{2})", d.parent.parent.name)
        m2 = re.fullmatch(r"S(\d{2})", d.parent.name)
        m3 = re.fullmatch(r"N(\d{2})", d.name)
        if m1 and m2 and m3 and d.is_dir():
            out[(int(m1.group(1)), int(m2.group(1)), int(m3.group(1)))] = d.name
    return out


def check_toc(book: str, base: Path, notes: Path) -> list[str]:
    toc = toc_units(book, notes)
    disk = disk_units(base)
    if not toc:
        raise Unavailable(f"{book}: TOC 无可解析目表")
    sections = NUMBERED_APPENDICES.get(book, {})
    appendix = {
        (c, s, n): title
        for (c, s), (count, title) in sections.items()
        for n in range(1, count + 1)
    }
    appendix_disk = {k for k in disk if k[:2] in sections}
    pools = [("TOC", toc, disk.keys() - appendix_disk)]
    if appendix:
        pools.append(("编号附录", appendix, appendix_disk))
    issues = []
    for label, expected, actual in pools:
        missing = sorted(expected.keys() - actual)
        extra = sorted(actual - expected.keys())
        print(f"[toc] {book}: {label} {len(expected)} 目，磁盘 {len(actual)} 目，"
              f"{label} 有磁盘无 {len(missing)}，磁盘有 {label} 无 {len(extra)}")
        for c, s, n in missing[:10]:
            print(f"    缺 C{c:02d}/S{s:02d}/N{n:02d}  {expected[c, s, n][:56]}")
        for c, s, n in extra[:10]:
            print(f"    多 C{c:02d}/S{s:02d}/N{n:02d}")
        issues.extend(f"{book} 缺 {k}" for k in missing)
    return issues


# ---------------------------------------------------------------- 3. heads


def page_reads(page) -> list[tuple[int | None, int]]:
    """页眉带与页脚带里印出的页码读数，(章号或 None, 页)。"""
    lines = []
    for blk in page.get_text("dict")["blocks"]:
        if blk.get("type") != 0:
            continue
        for ln in blk["lines"]:
            t = " ".join("".join(s["text"] for s in ln["spans"]).split())
            if t:
                lines.append((round(ln["bbox"][1], 1), t))
    lines.sort()
    out, seen = [], set()
    for _, t in lines[:3] + lines[-4:]:
        got = num_of(t)
        if got[1] is not None and got not in seen:
            seen.add(got)
            out.append(got)
    return out


def num_of(t: str):
    """一行文本 → (章号或 None, 页码或 None)。"""
    m = re.fullmatch(r"(\d{1,3})", t)
    if m:
        return None, int(m.group(1))
    m = re.match(r"^([A-Z]{1,4})\s+([IVX1l]{1,5})\s*[.,]\s*(\d{1,3})\b", t)
    if m:
        raw = m.group(2).replace("1", "I").replace("l", "I").upper()
        return ROMAN.get(raw), int(m.group(3))
    m = re.fullmatch(r"([IVX]{1,5})\s*[.,\-]\s*(\d{1,3})", t)
    if m:
        return cnum(m.group(1)), int(m.group(2))
    m = re.match(r"^(\d{1,3})\s+([A-ZÀ-Ý][A-ZÀ-Ý\s.,'’\-]{4,})$", t)
    if m:
        return None, int(m.group(1))
    m = re.search(r"\b([IVX]{1,5})\s*[.,]\s*(\d{1,3})\b", t)
    if m:
        return cnum(m.group(1)), int(m.group(2))
    return None, None


def check_heads(book: str, base: Path, ebook: Path) -> list[str]:
    try:
        import pymupdf
    except ImportError:
        raise Unavailable("需要 pymupdf")
    docs: dict[str, object] = {}
    ok = no_read = miss = 0
    bad = []
    for sec, name, _u, nd in units_of_book(base):
        rec = nd / "record.md"
        src = field(rec, "来源PDF")
        pdf = parse_span(field(rec, "PDF 页序号"))
        pr = parse_span(field(rec, "印刷页码"))
        if not (src and pdf[1] and pr[1]):
            continue
        path = ebook / src
        if src not in docs:
            docs[src] = pymupdf.open(path) if path.exists() else None
        doc = docs[src]
        if doc is None:
            bad.append(f"{sec}/{name} 找不到来源 PDF：{src}")
            continue
        if pdf[1] > doc.page_count:
            bad.append(f"{sec}/{name} PDF 页 {pdf[1]} 超出 {doc.page_count}")
            continue
        reads = page_reads(doc[pdf[1] - 1])
        if not reads:
            no_read += 1
            continue
        if any(p == pr[1] and (c is None or pr[0] is None or c == pr[0]) for c, p in reads):
            ok += 1
        else:
            miss += 1
            shown = " | ".join(f"{c}.{p}" if c else str(p) for c, p in reads[:3])
            bad.append(f"{sec}/{name} p{pdf[1]} 台账 {pr[1]} 读作「{shown}」")
    if not ok and not bad and not miss:
        raise Unavailable("没有可读取的页码")
    print(f"[heads] {book}: 一致 {ok}，无页码 {no_read}，不一致 {miss}")
    for b in bad[:20]:
        print("   ", b)
    return bad


# ---------------------------------------------------------------- 4. disk


def check_disk(book: str, base: Path, dump: Path) -> list[str]:
    def key(j):
        return (j["start"]["page"], j["start"]["y"], tuple(tuple(s) for s in j["segs"]))

    ran = {}
    for line in dump.read_text(encoding="utf-8").splitlines():
        j = json.loads(line)
        for name, u in j["units"].items():
            ran[(j["section"], name)] = key(u)
    disk = {}
    for cj in sorted(base.glob("C*/S*/cuts.json")):
        sec = cj.parent.relative_to(base).as_posix()
        for name, u in json.loads(cj.read_text(encoding="utf-8"))["units"].items():
            disk[(sec, name)] = key(u)
    if not ran:
        raise Unavailable("干跑输入为空")
    diff = [k for k in sorted(set(ran) | set(disk)) if ran.get(k) != disk.get(k)]
    print(f"[disk] {book}: 干跑 {len(ran)} 目，磁盘 {len(disk)} 目，差异 {len(diff)} 目")
    for k in diff[:10]:
        print(f"    {k[0]}/{k[1]}")
        print(f"      干跑 {ran.get(k)}")
        print(f"      磁盘 {disk.get(k)}")
    return [f"{book} {k[0]}/{k[1]}" for k in diff]


# ---------------------------------------------------------------- 5. fresh


def check_fresh(book: str, base: Path, state: Path) -> list[str]:
    """判词指纹：每目录图像的 (名字, 大小, mtime) 摘要逐目拼接，再整体摘要。"""
    f = state / "materials-split" / f"check-{book}.json"
    if not f.exists():
        raise Unavailable(f"{book}: 无判词文件")
    j = json.loads(f.read_text(encoding="utf-8"))
    if not j:
        raise Unavailable("判词为空")
    stale = []
    for sec in sorted(j):
        items = []
        for nd in sorted(p for p in (base / sec).glob("N*") if p.is_dir()):
            imgs = sorted(p for p in (nd / "images").glob("*")
                          if p.suffix.lower() in (".png", ".jpg", ".jpeg"))
            items.append(hashlib.md5("|".join(
                f"{p.name}:{p.stat().st_size}:{int(p.stat().st_mtime)}"
                for p in imgs).encode("utf-8")).hexdigest()[:12])
        fp = hashlib.md5("|".join(items).encode("utf-8")).hexdigest()[:12]
        if j[sec].get("fp") != fp:
            stale.append(sec)
    print(f"[fresh] {book}: {len(j)} 节，过期 {len(stale)}"
          + ("：" + "、".join(stale[:10]) if stale else ""))
    return [f"{book} {s}" for s in stale]


# ---------------------------------------------------------------- CLI


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="素材（按目切图）收口核对")
    ap.add_argument("--root", default=str(app_paths.workspace()),
                    help="工作区根（含 Learning/LaTeXNotes/）")
    ap.add_argument("--book", action="append", default=[], help="只查指定书，可重复")
    ap.add_argument("--all", action="store_true", help="全部检查（disk 需另给输入，默认 manifest+toc）")
    ap.add_argument("--manifest", action="store_true")
    ap.add_argument("--toc", action="store_true")
    ap.add_argument("--heads", action="store_true", help="需要来源 PDF")
    ap.add_argument("--disk", metavar="DUMP", default="", help="干跑 dump.jsonl 路径")
    ap.add_argument("--fresh", action="store_true")
    ap.add_argument("--ebook-root", default="", help="电子书根（含各册 PDF）")
    ap.add_argument("--state-dir", default="", help="素材状态目录（默认 <root>/.workbuddy）")
    ap.add_argument("--json", action="store_true", help="输出每书每项诊断")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve()
    notes = root / "Learning/LaTeXNotes"
    state = Path(args.state_dir) if args.state_dir else root / ".workbuddy"
    ebook = Path(args.ebook_root) if args.ebook_root else default_ebook(root)
    available = books_of(root)
    books = args.book or available
    default = not (args.toc or args.manifest or args.heads or args.disk or args.fresh)
    checks = [
        ("manifest", args.manifest or args.all or default, check_manifest, ()),
        ("toc", args.toc or args.all or default, check_toc, (notes,)),
        ("heads", args.heads or args.all, check_heads, (ebook,)),
        ("disk", bool(args.disk), check_disk, (Path(args.disk),)),
        ("fresh", args.fresh or args.all, check_fresh, (state,)),
    ]
    rows = []
    for book in books or [""]:
        base = notes / book / "Materials"
        for key, enabled, check, extra in checks:
            if not enabled:
                continue
            output = io.StringIO()
            issues = []
            try:
                if book not in available or not base.resolve().is_relative_to(notes.resolve()):
                    raise ValueError("未找到有效的书及 Materials 目录")
                if key == "heads" and not ebook.is_dir():
                    raise Unavailable("缺电子书目录，请指定 --ebook-root")
                with contextlib.redirect_stdout(output):
                    issues = check(book, base, *extra)
                status = "failed" if issues else "passed"
            except Unavailable as exc:
                status, issues = "skipped", [str(exc)]
            except (OSError, ValueError, KeyError, TypeError, RuntimeError, IndexError) as exc:
                status, issues = "error", [str(exc)]
            row = dict(book=book, check=key, status=status, issues=issues, detail=output.getvalue().strip())
            rows.append(row)
            if not args.json:
                print(row["detail"] or f"[{key}] {book} {status} {' '.join(issues)}")
    states = {row["status"] for row in rows}
    status = ("error" if "error" in states else "failed" if "failed" in states else
              "incomplete" if "skipped" in states else "passed")
    if args.json:
        print(json.dumps(dict(schema_version=1, operation="materials-check",
                              status=status, checks=rows), ensure_ascii=False))
    else:
        print(f"检查结果 {status}，共 {len(rows)} 项，跳过 {sum(r['status']=='skipped' for r in rows)} 项")
    return {"passed": 0, "failed": 1, "error": 2, "incomplete": 3}[status]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
