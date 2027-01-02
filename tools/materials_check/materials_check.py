#!/usr/bin/env python3
"""materials_check.py — 素材（按目切图）的收口核对。

把「页图是否切对、是否存在」这一层的检查固化。五种检查，互不替代：

1. `manifest` 图数 = `cuts.json` 的 segs 段数；台账 `PDF 页序号` = segs
   首末页；
               `印刷页码` = 按该目首末页与台账偏移复算。
               这一项只保证库内自洽。
2. `toc`       `TOC.md` 的目表与 `Materials/C*/S*/N*` 的目集合逐节比对，
               报「TOC 有磁盘无」与「磁盘有 TOC 无」。后者多是 TOC
               漏列每节最后几个 no.
               或把附录编成了节，要落到书上原页判，不能只看目录。
3. `heads` 逐目取起点页的页眉/页脚 **印出的页码**，与台账 `印刷页码`
   比。
               这是页码偏移的独立证据（台账两列相减不算证据）。
4. `disk` 把 `slice_from_pages.py --all --dump` 的干跑结果与磁盘
   `cuts.json`
               逐目比 `(start.page, start.y, segs)`。
               差异要逐条看是「边界多两行」
               还是「整页缺失」——后者判图发现不了。
5. `fresh` `check-<书>.json` 的判词指纹是否等于当前图；不等说明图改过、
   结论过期。

用法：
    python -X utf8 WorkingTools/tools/materials_check/materials_check.py --all
    python -X utf8 WorkingTools/tools/materials_check/materials_check.py --book Algebra --heads
    python -X utf8 WorkingTools/tools/materials_check/materials_check.py --book Algebra --disk tmp/out/x.jsonl

口径（三次踩坑换来的）：
  · 页码读数不能用固定 clip 取：英文书把页码印在版心末行之后，
  法文书把页眉与正文首行
    并进同一个 OCR 块。一律整页取行、按 y 排序，只看顶部 3 行与底部 4
    行。
  · 节扉页与卷首页不印页码，读不到不是失败；判定偏移要靠同章有页码的页。
  · 读数与台账不一致先看差值：差 20 以上多是读到命题号、节号、段落号；
    差 1–3 才可能是真偏移差，要打开原页看。
  · 附录目录（`C*/A*/`）不在 `C*/S*/` 的 glob 里，统计「缺 cuts」
  时要把这层口径分开。
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app_paths


class _Unavailable(Exception):
    """请求的检查缺少所需输入。"""


_ROMAN = {
    "I": 1,
    "II": 2,
    "III": 3,
    "IV": 4,
    "V": 5,
    "VI": 6,
    "VII": 7,
    "VIII": 8,
    "IX": 9,
    "X": 10,
    "XI": 11,
    "XII": 12,
    "XIII": 13,
    "XIV": 14,
    "XV": 15,
    "XVI": 16,
    "XVII": 17,
    "XVIII": 18,
    "XIX": 19,
    "XX": 20,
}

#: 无章的书（`Fascicule de résultats` 一类）：§ 段落 → 素材入口号。
_CHAPTERLESS = {
    "Differential_and_Analytic_Manifolds": [(1, 7, 1), (8, 15, 2)],
}


# 公共


def default_ebook(root: Path) -> Path:
    """电子书根：优先 `<工作区旁>/电子书/00_Bourbaki`，其次
    `<工作区旁>/电子书`。

    `record.md` 的「来源PDF」是相对这一层的路径（`原版法文/…`、
    `英译本/…`），
    两种布局都试一次，找不到时由调用方提示用 `--ebook-root` 指定。
    """
    for cand in (root.parent / "电子书" / "00_Bourbaki", root.parent / "电子书"):
        if cand.is_dir():
            return cand
    return root.parent / "电子书"


def _books_of(root: Path) -> list[str]:
    """`Learning/LaTeXNotes/` 下带 `Materials/` 的书目录名。"""
    notes = root / "Learning/LaTeXNotes"
    if not notes.is_dir():
        return []
    return sorted(
        path.name
        for path in notes.iterdir()
        if path.is_dir() and (path / "Materials").is_dir()
    )


def _cnum(text: str) -> int | None:
    text = text.strip().upper()
    if text.isdigit():
        return int(text)
    return _ROMAN.get(text)


def parse_span(text: str):
    """台账页号 → （章号或 None，首，末）。`III.32-III.35` / `242-244` /
    `15`。
    """
    item = text.strip()
    match = re.fullmatch(r"([IVX]+)\.(\d{1,3})\s*[-–]\s*(?:([IVX]+)\.)?(\d{1,3})", item)
    if match:
        return _cnum(match.group(1)), int(match.group(2)), int(match.group(4))
    match = re.fullmatch(r"(\d{1,3})\s*[-–]\s*(\d{1,3})", item)
    if match:
        return None, int(match.group(1)), int(match.group(2))
    match = re.fullmatch(r"([IVX]+)\.(\d{1,3})", item)
    if match:
        return _cnum(match.group(1)), int(match.group(2)), int(match.group(2))
    match = re.fullmatch(r"(\d{1,3})", item)
    if match:
        return None, int(match.group(1)), int(match.group(1))
    return None, None, None


def field(record: Path, name: str) -> str:
    if not record.exists():
        return ""
    match = re.search(rf"^- {name}：(.+)$", record.read_text(encoding="utf-8"), re.M)
    return match.group(1).strip() if match else ""


def _units_of_book(base: Path):
    """逐目产出（节，目，cuts 单元，目录路径）。只扫 `C*/S*/`。"""
    for cj in sorted(base.glob("C*/S*/cuts.json")):
        sec = cj.parent.relative_to(base).as_posix()
        for name, item in sorted(
            json.loads(cj.read_text(encoding="utf-8"))["units"].items()
        ):
            yield sec, name, item, cj.parent / name


# 1. manifest


def _check_manifest(book: str, base: Path) -> list[str]:
    bad, tot_img, tot_seg = [], 0, 0
    checked = 0
    for sec, name, record, nd in _units_of_book(base):
        checked += 1
        rec = nd / "record.md"
        segs = record.get("segs") or []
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
                bad.append(
                    f"{sec}/{name} 印刷页 {pr[1]}-{pr[2]} != 复算 {want[0]}-{want[1]}"
                )
    if not checked:
        raise _Unavailable("没有可核对的 cuts 单元")
    print(f"[manifest] {book}: 图 {tot_img} 张，segs {tot_seg} 段，问题 {len(bad)} 条")
    for item in bad[:20]:
        print("   ", item)
    return bad


# 2. toc


# 原书的 Examples 组首与第一例共用一目，后续例分别编号。
_TOC_EXAMPLE_GROUPS = {("Integral_Theory", 7, 3): 3}
_TOC_ITEM = re.compile(r"\*?\s*(?:(\d{1,2})\.)?(\d{1,2})")

# 项目 TOC.md 仅收正文。下列编号附录用 S 目录承载，
# 须单独与原书目录核对。
# 李群英译本 IV–VI 册 PDF p7；VII–IX 册 PDF p6、p10。
NUMBERED_APPENDICES = {
    "Lie_Groups_and_Lie_Algebras": {
        (4, 3): (3, "Appendix. Graphs"),
        (7, 6): (2, "Appendix I - Polynomial maps and Zariski topology"),
        (9, 10): (3, "Appendix I - Structure of compact groups"),
        (9, 11): (
            2,
            "Appendix II - Representations of real, complex or quaternionic type",
        ),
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
        text = line.strip()
        if re.match(r"^##\s+册[:：]", text):
            base += max_ch
            max_ch, ch, sec, in_table, first = 0, 0, 0, False, None
            continue
        match = re.match(r"^###\s+第\s*([IVXLC0-9]+)\s*章", text)
        if match:
            ch = _cnum(match.group(1)) or 0
            if first is None:
                first = ch
            max_ch = max(max_ch, ch - first + 1)
            sec, in_table = 0, False
            continue
        match = re.match(r"^#{3,4}\s+§\s*(\d+)\s*[.．]?\s*(.*)$", text)
        if match:
            sec = int(match.group(1))
            in_table = False
            continue
        if re.match(r"^\|\s*目\s*\|\s*标题\s*\|", text):
            in_table = True
            examples_start = None
            continue
        if not in_table:
            continue
        if not text.startswith("|"):
            in_table = False
            continue
        cells = [part.strip() for part in text.strip("|").split("|")]
        if len(cells) < 2 or set(cells[0]) <= set("-: "):
            continue
        num, title = cells[0], cells[1]
        item = _TOC_ITEM.fullmatch(num)
        if item is None:
            continue
        sec_use = int(item[1]) if item[1] else sec
        n2 = int(item[2])
        if book in _CHAPTERLESS:
            chapter = next(
                (
                    chapter
                    for lo, hi, chapter in _CHAPTERLESS[book]
                    if lo <= sec_use <= hi
                ),
                None,
            )
            if chapter is None:
                continue
            lo = next(lo for lo, hi, cc in _CHAPTERLESS[book] if cc == chapter)
            c_use, s_use = chapter, sec_use - lo + 1
        else:
            c_use, s_use = base + (ch - (first or 1) + 1), sec_use
        if not c_use or not s_use:
            continue
        if examples_start is not None and not item[1]:
            # 保留子目原号的间隔，目录漏列某例时不向前补号。
            n2 = examples_start + n2 - 1
        elif title.casefold() == "examples" and n2 == _TOC_EXAMPLE_GROUPS.get(
            (book, c_use, s_use)
        ):
            examples_start = n2
            continue
        out[(c_use, s_use, n2)] = title
    return out


def _disk_units(base: Path) -> dict[tuple[int, int, int], str]:
    out = {}
    for path in base.glob("C*/S*/N*"):
        m1 = re.fullmatch(r"C(\d{2})", path.parent.parent.name)
        m2 = re.fullmatch(r"S(\d{2})", path.parent.name)
        m3 = re.fullmatch(r"N(\d{2})", path.name)
        if m1 and m2 and m3 and path.is_dir():
            out[(int(m1.group(1)), int(m2.group(1)), int(m3.group(1)))] = path.name
    return out


def check_toc(book: str, base: Path, notes: Path) -> list[str]:
    toc = toc_units(book, notes)
    disk = _disk_units(base)
    if not toc:
        raise _Unavailable(f"{book}: TOC 无可解析目表")
    sections = NUMBERED_APPENDICES.get(book, {})
    appendix = {
        (item, section, index): title
        for (item, section), (count, title) in sections.items()
        for index in range(1, count + 1)
    }
    appendix_disk = {k for k in disk if k[:2] in sections}
    pools = [("TOC", toc, disk.keys() - appendix_disk)]
    if appendix:
        pools.append(("编号附录", appendix, appendix_disk))
    issues = []
    for label, expected, actual in pools:
        missing = sorted(expected.keys() - actual)
        extra = sorted(actual - expected.keys())
        print(
            f"[toc] {book}: {label} {len(expected)} 目，磁盘 {len(actual)} 目，"
            f"{label} 有磁盘无 {len(missing)}，磁盘有 {label} 无 {len(extra)}"
        )
        for item, section, name in missing[:10]:
            print(
                f"    缺 C{item:02d}/S{section:02d}/N{name:02d}  {expected[item, section, name][:56]}"
            )
        for item, section, name in extra[:10]:
            print(f"    多 C{item:02d}/S{section:02d}/N{name:02d}")
        issues.extend(f"{book} 缺 {k}" for k in missing)
    return issues


# 3. heads


def _page_reads(page) -> list[tuple[int | None, int]]:
    """页眉带与页脚带里印出的页码读数，（章号或 None，页）。"""
    lines = []
    for blk in page.get_text("dict")["blocks"]:
        if blk.get("type") != 0:
            continue
        for ln in blk["lines"]:
            text = " ".join("".join(span["text"] for span in ln["spans"]).split())
            if text:
                lines.append((round(ln["bbox"][1], 1), text))
    lines.sort()
    out, seen = [], set()
    for _, text in lines[:3] + lines[-4:]:
        got = _num_of(text)
        if got[1] is not None and got not in seen:
            seen.add(got)
            out.append(got)
    return out


def _num_of(text: str):
    """一行文本 → （章号或 None，页码或 None）。"""
    match = re.fullmatch(r"(\d{1,3})", text)
    if match:
        return None, int(match.group(1))
    match = re.match(r"^([A-Z]{1,4})\s+([IVX1l]{1,5})\s*[.,]\s*(\d{1,3})\b", text)
    if match:
        raw = match.group(2).replace("1", "I").replace("l", "I").upper()
        return _ROMAN.get(raw), int(match.group(3))
    match = re.fullmatch(r"([IVX]{1,5})\s*[.,\-]\s*(\d{1,3})", text)
    if match:
        return _cnum(match.group(1)), int(match.group(2))
    match = re.match(r"^(\d{1,3})\s+([A-ZÀ-Ý][A-ZÀ-Ý\s.,'’\-]{4,})$", text)
    if match:
        return None, int(match.group(1))
    match = re.search(r"\b([IVX]{1,5})\s*[.,]\s*(\d{1,3})\b", text)
    if match:
        return _cnum(match.group(1)), int(match.group(2))
    return None, None


def _check_heads(book: str, base: Path, ebook: Path) -> list[str]:
    try:
        import pymupdf
    except ImportError:
        raise _Unavailable("需要 pymupdf")
    docs: dict[str, object] = {}
    ok = no_read = miss = 0
    bad = []
    for sec, name, _u, nd in _units_of_book(base):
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
        reads = _page_reads(doc[pdf[1] - 1])
        if not reads:
            no_read += 1
            continue
        if any(
            page == pr[1] and (item is None or pr[0] is None or item == pr[0])
            for item, page in reads
        ):
            ok += 1
        else:
            miss += 1
            shown = " | ".join(
                f"{item}.{page}" if item else str(page) for item, page in reads[:3]
            )
            bad.append(f"{sec}/{name} p{pdf[1]} 台账 {pr[1]} 读作「{shown}」")
    if not ok and not bad and not miss:
        raise _Unavailable("没有可读取的页码")
    print(f"[heads] {book}: 一致 {ok}，无页码 {no_read}，不一致 {miss}")
    for item in bad[:20]:
        print("   ", item)
    return bad


# 4. disk


def _check_disk(book: str, base: Path, dump: Path) -> list[str]:
    def key(j):
        return (
            j["start"]["page"],
            j["start"]["y"],
            tuple(tuple(segment) for segment in j["segs"]),
        )

    ran = {}
    for line in dump.read_text(encoding="utf-8").splitlines():
        j = json.loads(line)
        for name, value in j["units"].items():
            ran[(j["section"], name)] = key(value)
    disk = {}
    for cj in sorted(base.glob("C*/S*/cuts.json")):
        sec = cj.parent.relative_to(base).as_posix()
        for name, value in json.loads(cj.read_text(encoding="utf-8"))["units"].items():
            disk[(sec, name)] = key(value)
    if not ran:
        raise _Unavailable("干跑输入为空")
    diff = [k for k in sorted(set(ran) | set(disk)) if ran.get(k) != disk.get(k)]
    print(
        f"[disk] {book}: 干跑 {len(ran)} 目，磁盘 {len(disk)} 目，差异 {len(diff)} 目"
    )
    for k in diff[:10]:
        print(f"    {k[0]}/{k[1]}")
        print(f"      干跑 {ran.get(k)}")
        print(f"      磁盘 {disk.get(k)}")
    return [f"{book} {k[0]}/{k[1]}" for k in diff]


# 5. fresh


def _check_fresh(book: str, base: Path, state: Path) -> list[str]:
    """判词指纹：每目录图像的（名字，大小，mtime）摘要逐目拼接，
    再整体摘要。
    """
    path = state / "materials-split" / f"check-{book}.json"
    if not path.exists():
        raise _Unavailable(f"{book}: 无判词文件")
    j = json.loads(path.read_text(encoding="utf-8"))
    if not j:
        raise _Unavailable("判词为空")
    stale = []
    for sec in sorted(j):
        items = []
        for nd in sorted(path for path in (base / sec).glob("N*") if path.is_dir()):
            imgs = sorted(
                path
                for path in (nd / "images").glob("*")
                if path.suffix.lower() in (".png", ".jpg", ".jpeg")
            )
            items.append(
                hashlib.md5(
                    "|".join(
                        f"{image.name}:{image.stat().st_size}:{int(image.stat().st_mtime)}"
                        for image in imgs
                    ).encode("utf-8"),
                    usedforsecurity=False,
                ).hexdigest()[:12]
            )
        fp = hashlib.md5(
            "|".join(items).encode("utf-8"), usedforsecurity=False
        ).hexdigest()[:12]
        if j[sec].get("fp") != fp:
            stale.append(sec)
    print(
        f"[fresh] {book}: {len(j)} 节，过期 {len(stale)}"
        + ("：" + "、".join(stale[:10]) if stale else "")
    )
    return [f"{book} {item}" for item in stale]


# CLI


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="素材（按目切图）收口核对")
    ap.add_argument(
        "--root",
        default=str(app_paths.workspace()),
        help="工作区根（含 Learning/LaTeXNotes/）",
    )
    ap.add_argument("--book", action="append", default=[], help="只查指定书，可重复")
    ap.add_argument(
        "--all",
        action="store_true",
        help="全部检查（disk 需另给输入，默认 manifest+toc）",
    )
    ap.add_argument("--manifest", action="store_true")
    ap.add_argument("--toc", action="store_true")
    ap.add_argument("--heads", action="store_true", help="需要来源 PDF")
    ap.add_argument("--disk", metavar="DUMP", default="", help="干跑 dump.jsonl 路径")
    ap.add_argument("--fresh", action="store_true")
    ap.add_argument("--ebook-root", default="", help="电子书根（含各册 PDF）")
    ap.add_argument(
        "--state-dir", default="", help="素材状态目录（默认 <root>/.workbuddy）"
    )
    ap.add_argument("--json", action="store_true", help="输出每书每项诊断")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve()
    notes = root / "Learning/LaTeXNotes"
    state = Path(args.state_dir) if args.state_dir else root / ".workbuddy"
    ebook = Path(args.ebook_root) if args.ebook_root else default_ebook(root)
    available = _books_of(root)
    books = args.book or available
    default = not (args.toc or args.manifest or args.heads or args.disk or args.fresh)
    checks = [
        ("manifest", args.manifest or args.all or default, _check_manifest, ()),
        ("toc", args.toc or args.all or default, check_toc, (notes,)),
        ("heads", args.heads or args.all, _check_heads, (ebook,)),
        ("disk", bool(args.disk), _check_disk, (Path(args.disk),)),
        ("fresh", args.fresh or args.all, _check_fresh, (state,)),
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
                if book not in available or not base.resolve().is_relative_to(
                    notes.resolve()
                ):
                    raise ValueError("未找到有效的书及 Materials 目录")
                if key == "heads" and not ebook.is_dir():
                    raise _Unavailable("缺电子书目录，请指定 --ebook-root")
                with contextlib.redirect_stdout(output):
                    issues = check(book, base, *extra)
                status = "failed" if issues else "passed"
            except _Unavailable as exc:
                status, issues = "skipped", [str(exc)]
            except (
                OSError,
                ValueError,
                KeyError,
                TypeError,
                RuntimeError,
                IndexError,
            ) as exc:
                status, issues = "error", [str(exc)]
            row = dict(
                book=book,
                check=key,
                status=status,
                issues=issues,
                detail=output.getvalue().strip(),
            )
            rows.append(row)
            if not args.json:
                print(row["detail"] or f"[{key}] {book} {status} {' '.join(issues)}")
    states = {row["status"] for row in rows}
    status = (
        "error"
        if "error" in states
        else (
            "failed"
            if "failed" in states
            else "incomplete" if "skipped" in states else "passed"
        )
    )
    if args.json:
        print(
            json.dumps(
                dict(
                    schema_version=1,
                    operation="materials-check",
                    status=status,
                    checks=rows,
                ),
                ensure_ascii=False,
            )
        )
    else:
        print(
            f"检查结果 {status}，共 {len(rows)} 项，跳过 {sum(record['status']=='skipped' for record in rows)} 项"
        )
    return {"passed": 0, "failed": 1, "error": 2, "incomplete": 3}[status]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
