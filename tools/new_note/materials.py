#!/usr/bin/env python3
"""materials.py — `Materials/` 的目录骨架与 md 生成。

格式判据只看 `.workbuddy/refs/REF-content-materials.md`（写作流程见
REF-writing-workflow.md），
本模块不另立规则。三件事：

1. `entries_from_outline` —— 大纲树 → 资料目清单（C##/S##/N##、章直挂目
   C##/N##、附录 A##）
2. `build` —— 按清单建目录与 md（只补缺失，不覆盖已有登记）
3. `fill_existing` —— 对已有书补齐骨架缺口（images/、review.md 等）

生成的文件与写法：

    Materials/C##/S##/N##/images/           空目录占位（.gitkeep）
    Materials/C##/S##/N##/body.md 正文草稿（首次完整输出 / 最终采用稿）
    Materials/C##/S##/N##/proof.md          证明稿
    Materials/C##/S##/N##/record.md         处理记录，字段与顺序照规范
    Materials/C##/S##/review.md 一节一表，各审核阶段默认「未检查」
    <缩写>_Content.md 由 content_catalog.py 从台账生成，本模块只调用

`record.md` 里能从仓库自身推出来的字段就填好：`TeX`、
`印作`（文件名去编号、下划线换空格）、
`来源PDF` 读 `Source.md` 的分册表或旧版「覆盖」条目，
原书章与笔记章的映射只取显式记录；
页码类没有依据，写「待填写」。
"""

from __future__ import annotations

import re

#: review.md 的列，顺序即规范里的顺序；改这里等于改所有新书的核对表
_REVIEW_COLUMNS = (
    "目编号",
    "标题",
    "TeX",
    "正文整理",
    "来源对照",
    "数学审核",
    "证明回填",
    "总结导引",
    "疑点",
    "结论",
)

_STATUS = "未检查"
_PENDING = "待填写"

#: record.md 的字段顺序（规范第二节）。新增字段加在这里，`_record_text`
#: 会自动跟。
_RECORD_FIELDS = (
    "TeX",
    "PDF 页序号",
    "印刷页码",
    "印作",
    "原题",
    "证明位置与待补事项",
    "待核对问题",
    "来源PDF",
    "章级来源",
    "来源定位层级",
    "页图裁切",
)

_NUM_PREFIX = re.compile(r"^\d+_")
_APPENDIX = re.compile(r"^Appendix", re.I)


def is_appendix(name):
    """目录名是否附录（规范：`Appendix_<Title>`，
    排在该章最后一节之后）。
    """
    return bool(_APPENDIX.match(name))


def _strip_number(name):
    """删除 `3_Witt_polynomials` 一类前导编号，
    返回 `Witt_polynomials`。
    """
    return _NUM_PREFIX.sub("", name)


def _printed_title(dir_name):
    """目录名 → `印作`：去编号前缀，下划线换空格（规范：与 .tex
    文件名一致）。
    """
    return _strip_number(dir_name).replace("_", " ").strip()


def numbered_name(node, index):
    """目录/文件名：显式 `3_xxx` 照用；附录不补号；其余按层内序号补。

    附录按规范写成 `Appendix_<Title>`，补上数字会让「排在最后一节之后」
    这条判据失效，
    也会让 `Materials/C01/A01` 与 TeX 目录对不上。
    """
    name = node["name"]
    if _NUM_PREFIX.match(name) or is_appendix(name):
        return name
    return f"{index}_{name}"


# Source.md


def _section_blocks(text):
    """把 Source.md 按 `## 标题` 切成 [(标题, [行])]。"""
    blocks, title, buf = [], None, []
    for ln in text.splitlines():
        if ln.startswith("## "):
            if title is not None:
                blocks.append((title, buf))
            title, buf = ln[3:].strip(), []
        elif title is not None:
            buf.append(ln)
    if title is not None:
        blocks.append((title, buf))
    return blocks


_COVER = re.compile(r"原\s*C(\d+)\s*[；;]\s*笔记\s*C(\d+)")
_CHAPTER_RANGE = re.compile(r"C?(\d{1,2})(?:\s*[-–—~～至]\s*C?(\d{1,2}))?", re.I)


def _volume_language(path, default):
    if re.search(r"(?:^|/)(?:原版法文|法文版)(?:/|$)", path):
        return "法文"
    if re.search(r"(?:^|/)(?:英译本|英文版)(?:/|$)", path):
        return "英文"
    return default if default in {"法文", "法语", "英文", "英语", "中文"} else ""


def read_source_map(text):
    """读 `Source.md`，返回 {笔记章号: {"pdf": 册路径, "note": 章级来源,
    "lang": 语言}}。

    「分册」表给出章号范围对应的文件，覆盖重叠的章不猜选。旧版每册一节，
    `- PDF标识：…` 与 `E 原C01；笔记C01`
    明确指定原书章怎样映射到笔记章，优先采用。
    """
    out, ambiguous = {}, set()
    blocks = _section_blocks(text)
    default_lang = next(
        (
            ln.strip().partition("：")[2].strip()
            for title, lines in blocks
            if title == "元信息"
            for ln in lines
            if ln.strip().startswith("- 语言：")
        ),
        "",
    )
    for title, lines in blocks:
        if title != "分册" and not title.startswith("来源政策"):
            continue
        in_volume_table = False
        for line in lines:
            if not line.strip().startswith("|"):
                in_volume_table = False
                continue
            cells = [
                cell.strip().strip("`") for cell in line.strip().strip("|").split("|")
            ]
            if len(cells) != 4:
                in_volume_table = False
                continue
            if (
                cells[0] == "章"
                and cells[1].startswith("册")
                and cells[2:] == ["页数", "sha1"]
            ):
                in_volume_table = True
                continue
            if not in_volume_table:
                continue
            match = _CHAPTER_RANGE.fullmatch(cells[0])
            path = cells[1].replace("\\", "/").removeprefix("00_Bourbaki/")
            if (
                not match
                or not path
                or not path.lower().endswith((".pdf", ".djvu", ".djv"))
            ):
                continue
            first = int(match[1])
            last = int(match[2]) if match[2] else first
            if not 1 <= first <= last:
                continue
            entry = {
                "pdf": path,
                "note": "",
                "lang": _volume_language(path, default_lang),
            }
            for chapter in range(first, last + 1):
                if chapter in out and out[chapter] != entry:
                    ambiguous.add(chapter)
                out[chapter] = entry
    for chapter in ambiguous:
        out.pop(chapter)
    for title, lines in blocks:
        pdf, lang, items = "", "", []
        for ln in lines:
            value = ln.strip()
            if value.startswith("- PDF标识："):
                pdf = value.split("：", 1)[1].split("·")[0].strip()
            elif value.startswith("- 语言："):
                lang = value.split("：", 1)[1].strip()
            elif value.startswith("- ") and _COVER.search(value):
                items.append(value[2:].strip())
        for item in items:
            module = _COVER.search(item)
            if not module:
                continue
            element = int(module.group(2))
            note = item.strip()  # 原样保留「（代数章偏移+4）」这类限定，与既有台账一致
            out[element] = {"pdf": pdf, "note": note, "lang": lang}
    return out


# 文件内容


def _record_text(ident, tex, title, src=None):
    """`record.md` 全文。`src` 是 `read_source_map()` 的一项，
    缺信息就写「未检查」。
    """
    src = src or {}
    values = {
        "TeX": tex,
        "PDF 页序号": _PENDING,
        "印刷页码": _PENDING,
        "印作": title,
        "原题": (
            _PENDING
            if any(name in (src.get("lang") or "") for name in ("法文", "法语"))
            else ""
        ),
        "证明位置与待补事项": _STATUS,
        "待核对问题": _STATUS,
        "来源PDF": src.get("pdf") or _STATUS,
        "章级来源": src.get("note") or _STATUS,
        "来源定位层级": "",
        "页图裁切": "",
    }
    lines = [f"# {ident} 处理记录", ""]
    for item in _RECORD_FIELDS:
        if values.get(item):
            lines.append(f"- {item}：{values[item]}")
    return "\n".join(lines) + "\n"


def _review_text(rows):
    """一节/一附录的 `review.md`。`rows` 是 [(目编号, 标题, TeX)]。"""
    head = "| " + " | ".join(_REVIEW_COLUMNS) + " |\n"
    sep = "|" + "---|" * len(_REVIEW_COLUMNS) + "\n"
    body = "".join(
        f"| {ident} | {title} | {tex} | " + " | ".join([_STATUS] * 7) + " |\n"
        for ident, title, tex in rows
    )
    return head + sep + body


def _body_text(ident):
    return f"# {ident} 正文\n\n## 首次完整输出\n\n## 最终采用稿\n"


def _proof_text(ident):
    return f"# {ident} 证明\n\n## 首次完整输出\n\n## 最终采用稿\n"


# 大纲 → 清单


class MaterialsError(Exception):
    """大纲结构没法映射成资料编号，由调用方打印。"""


def entries_from_outline(tree, levels, direct=()):
    """大纲树 → 资料目清单。每条是 dict：code / dir / tex / title /
    ident / review。

    编号规则（`levels` 只用来判断结构有几层，不决定编号）：

    - 三层（章-节-目）：`C##/S##/N##`；
    - 两层（章-目，书上无 §）：`C##/N##`；
    - `direct` 列出的章（1 起，不含附录），即便三层也按章直挂目编号；
    - 顶层附录节点：`A##/N##`；章内附录节点（节位，名字以 Appendix
      开头）：`C##/A##/N##`。

    `direct` 与 `depth` 的关系由 `new_note.build_content` 保持一致：
    章直挂目的章，其子节点
    就是目级 `.tex`，中间不建节目录。
    """
    depth = len(levels)
    if depth < 2:
        raise MaterialsError(
            "资料模式至少要两层大纲（章-目 或 章-节-目）；只有一层时目直接就是正文文件，"
            "没有可登记的资料层"
        )

    out, c_no, a_root = [], 0, 0
    for position, node in enumerate(tree, 1):
        name = node["name"]
        chapter_dir = numbered_name(node, position)
        if is_appendix(name):
            a_root += 1
            value = a_root
            for index, child in enumerate(node["children"], 1):
                if child["children"]:
                    raise MaterialsError(
                        f"顶层附录 {name} 下面还有一层子目录；书级附录按 `Materials/A{value:02d}/N##` "
                        f"平铺，请把附录里的目直接写在大纲的下一层"
                    )
                out.append(
                    _entry(
                        f"A{value:02d}",
                        None,
                        index,
                        child,
                        (chapter_dir, numbered_name(child, index)),
                    )
                )
            continue

        c_no += 1
        chapter = c_no
        if node.get("direct") or chapter in direct or depth == 2:
            for index, child in enumerate(node["children"], 1):
                if child["children"]:
                    raise MaterialsError(
                        f"第 {chapter} 章被标成章直挂目，但目 {child['name']} 下面还有一层；"
                        f"章直挂目时目下面不能再有子目录"
                    )
                out.append(
                    _entry(
                        f"C{chapter:02d}",
                        None,
                        index,
                        child,
                        (chapter_dir, numbered_name(child, index)),
                    )
                )
            continue

        s_no = a_in_c = 0
        for position, sec in enumerate(node["children"], 1):
            # 存量笔记也有 5_Appendix 这样的章内附录，保留原目录名。
            if (
                is_appendix(sec["name"])
                or _strip_number(sec["name"]).casefold() == "appendix"
            ):
                a_in_c += 1
                kind, text = "A", a_in_c
            else:
                s_no += 1
                kind, text = "S", s_no
            sec_dir = numbered_name(sec, position)
            for index, item in enumerate(sec["children"], 1):
                out.append(
                    _entry(
                        f"C{chapter:02d}",
                        (kind, text),
                        index,
                        item,
                        (chapter_dir, sec_dir, numbered_name(item, index)),
                    )
                )
    return out


def _entry(chapter_code, section, count, leaf, path_parts):
    """拼一条清单：`Materials/C01/S01/N01` 与对应 TeX 路径。"""
    if section:
        kind, text = section
        dir_rel = f"{chapter_code}/{kind}{text:02d}/N{count:02d}"
    else:
        dir_rel = f"{chapter_code}/N{count:02d}"
    leaf_name = path_parts[-1]
    tex = "/".join(["Content", *path_parts[:-1], f"{leaf_name}.tex"])
    ident_tail = dir_rel.replace("/", "-")
    return {
        "code": dir_rel,
        "dir": dir_rel,
        "review": dir_rel.rsplit("/", 1)[0],
        "tex": tex,
        "title": _printed_title(leaf_name),
        "ident": None,  # 缩写由 build() 补
        "_ident_tail": ident_tail,
        # 书级附录 A## 不挂到某一章，来源两栏只能写「未检查」
        "_chapter": (int(chapter_code[1:]) if chapter_code[0] == "C" else None),
        "_name": leaf_name,
    }


# 落盘


def build(
    materials_dir, entries, abbr, source_map=None, drafts=True, dry=False, log=print
):
    """按清单建目录与 md。**只建缺失的**，已存在的登记一律不动。

    返回 (created, skipped)：created 是新建的相对路径，skipped
    是已存在而跳过的。
    """
    source_map = source_map or {}
    materials_dir = _p(materials_dir)
    created, skipped = [], []

    def mk(path, text, why=""):
        rel = path.relative_to(materials_dir).as_posix()
        if path.exists():
            skipped.append(rel)
            return
        created.append(rel + (f"（{why}）" if why else ""))
        if not dry:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="")

    reviews = {}
    for entry in entries:
        data = materials_dir / entry["dir"]
        ident = f"{abbr}-{entry['_ident_tail']}"
        src = source_map.get(entry["_chapter"])
        mk(data / "images" / ".gitkeep", "")
        mk(data / "record.md", _record_text(ident, entry["tex"], entry["title"], src))
        if drafts:
            mk(data / "body.md", _body_text(ident))
            mk(data / "proof.md", _proof_text(ident))
        reviews.setdefault(entry["review"], []).append(
            (ident, entry["_name"], entry["tex"])
        )

    for rel, rows in reviews.items():
        rows.sort(key=lambda record: record[0])
        mk(materials_dir / rel / "review.md", _review_text(rows))

    log(
        f"  {'将新建' if dry else '已新建'} {len(created)} 项，"
        f"已存在跳过 {len(skipped)} 项"
    )
    return created, skipped


def _p(value):
    from pathlib import Path

    return Path(value)


# 已有书补齐

_CODE_DIR = re.compile(r"^(C\d{2}|A\d{2})(?:/(S\d{2}|A\d{2}))?(?:/N(\d{2}))?$")


def scan_existing(materials_dir):
    """读出已有资料树。返回 [(相对目录, 章号, 节型, 节号, 目号, record
    的 TeX)]。

    只认规范里的三种形状：`C##/S##/N##`、`C##/A##/N##`、`C##/N##`、
    `A##/N##`。
    """
    materials_dir = _p(materials_dir)
    out = []
    for rec in sorted(materials_dir.rglob("record.md")):
        rel = rec.parent.relative_to(materials_dir).as_posix()
        match = _CODE_DIR.match(rel)
        if not match:
            continue
        tex = ""
        try:
            for ln in rec.read_text(encoding="utf-8", errors="replace").splitlines():
                if ln.startswith("- TeX："):
                    tex = ln.split("：", 1)[1].strip()
                    break
        except OSError:
            pass
        out.append((rel, match.group(1), match.group(2), match.group(3), tex))
    return out


def _title_from_tex(tex):
    """TeX 路径 → 目录名（review.md 的「标题」列）。`…/1_X.tex` 与
    `…/1_X/index.tex` 都给 `1_X`。
    """
    tail = tex.rstrip("/").rsplit("/", 1)[-1]
    stem = tail[:-4] if tail.endswith(".tex") else tail
    if stem == "index":
        stem = tex.rstrip("/").rsplit("/", 2)[-2]
    return stem or tex


def fill_existing(materials_dir, abbr, drafts=False, dry=False, log=print):
    """给已有书补齐骨架：每目 `images/`、每节 `review.md`；`drafts`
    为真才补 body/proof。

    不新建 `record.md` —— 没有台账就不知道 TeX 路径，
    凭空补一份会把编号与正文绑错；
    这类缺口在返回值的 `manual` 里列出，留给人工。
    返回 (created, skipped, manual)。
    """
    materials_dir = _p(materials_dir)
    rows = scan_existing(materials_dir)
    if not rows:
        raise MaterialsError(f"{materials_dir} 下没有可识别的台账（record.md）")

    created, skipped, manual = [], [], []
    reviews = {}
    for rel, c_code, s_code, n_code, tex in rows:
        if not n_code:
            parent = materials_dir / rel
            has_children = any(
                path.is_dir() and re.match(r"^N\d{2}$", path.name)
                for path in parent.iterdir()
            )
            if has_children or tex.endswith("/index.tex"):
                # 节下已挂目；或正文直接写在节的 index.tex
                # 里（节即叶子），两种都正常
                continue
            manual.append(f"{rel}：只有节级记录、下面没有目目录，未处理")
            continue
        data = materials_dir / rel
        ident = f"{abbr}-{rel.replace('/', '-')}"

        def mk(path, text):
            record = path.relative_to(materials_dir).as_posix()
            if path.exists():
                skipped.append(record)
                return
            created.append(record)
            if not dry:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8", newline="")

        # `.gitkeep` 只为让 Git 记住空目录：目录已有页图时不必再放
        img = data / "images"
        if not img.is_dir() or not any(img.iterdir()):
            mk(img / ".gitkeep", "")
        if drafts:
            mk(data / "body.md", _body_text(ident))
            mk(data / "proof.md", _proof_text(ident))
        review_rel = rel.rsplit("/", 1)[0]
        reviews.setdefault(review_rel, []).append(
            (ident, _title_from_tex(tex) or rel.rsplit("/", 1)[1], tex)
        )

    for rel, items in reviews.items():
        items.sort(key=lambda record: record[0])
        value = materials_dir / rel / "review.md"
        record = value.relative_to(materials_dir).as_posix()
        if value.exists():
            skipped.append(record)
            continue
        created.append(record)
        if not dry:
            value.parent.mkdir(parents=True, exist_ok=True)
            value.write_text(_review_text(items), encoding="utf-8", newline="")

    log(
        f"  {'将补' if dry else '已补'} {len(created)} 项，已存在 {len(skipped)} 项"
        + (f"，需人工 {len(manual)} 项" if manual else "")
    )
    return created, skipped, manual


# 自检


def self_test():
    """合成一本小书跑一遍：编号、字段顺序、review 列、幂等、
    章直挂目与附录。
    """
    import tempfile
    from pathlib import Path

    def node(name, kids=(), direct=False):
        mapping = {"name": name, "label": name, "children": list(kids)}
        if direct:
            mapping["direct"] = True
        return mapping

    fails = []

    def check(name, cond, extra=""):
        if not cond:
            fails.append(name + (f"（{extra}）" if extra else ""))

    tree = [
        node(
            "1_Chapter",
            [
                node("1_Sec", [node("1_item_a"), node("2_item_b")]),
                node("Appendix_X", [node("1_item_c")]),
            ],
        ),
        node("2_Flat", [node("1_item_d"), node("2_item_e")], direct=True),
        node("Appendix_A", [node("1_item_f")]),
    ]
    entries = entries_from_outline(tree, ["chapter", "section", "subsection"])
    codes = [entry["code"] for entry in entries]
    expect = [
        "C01/S01/N01",
        "C01/S01/N02",
        "C01/A01/N01",
        "C02/N01",
        "C02/N02",
        "A01/N01",
    ]
    check("编号", codes == expect, ", ".join(codes))
    old = entries_from_outline(
        [node("1_Chapter", [node("5_Appendix", [node("1_Item")])])],
        ["chapter", "section", "subsection"],
    )
    check(
        "存量带序号附录",
        old[0]["code"] == "C01/A01/N01"
        and old[0]["tex"] == "Content/1_Chapter/5_Appendix/1_Item.tex",
    )

    source = (
        "## Vol One\n\n- 语言：英文\n- PDF标识：00_Bourbaki/vol1.pdf · 300p · sha1:aa\n"
        "- 覆盖：\n  - A 原C01；笔记C01\n  - A 原C02；笔记C02\n"
    )
    smap = read_source_map(source)
    check("来源PDF 解析", smap.get(1, {}).get("pdf") == "00_Bourbaki/vol1.pdf")
    check("章级来源 解析", smap.get(2, {}).get("note") == "A 原C02；笔记C02")
    table = (
        "## 元信息\n\n- 语言：英文\n\n## 分册\n\n"
        "| 章 | 册（相对 `00_Bourbaki/` 的路径） | 页数 | sha1 |\n"
        "| --- | --- | --- | --- |\n"
        "| C01–C03 | `原版法文/vol-f.pdf` | 100 | `a` |\n"
        "| 3 | `00_Bourbaki/vol-e.pdf` | 150 | `b` |\n"
        "| 4 | `00_Bourbaki/vol-e.pdf` | 150 | `b` |\n"
        "| 5 | 待填写 | 待填写 | 待填写 |\n"
    )
    table_map = read_source_map(table)
    check("分册范围", sorted(table_map) == [1, 2, 4])
    check(
        "册路径与语言",
        table_map.get(1) == {"pdf": "原版法文/vol-f.pdf", "note": "", "lang": "法文"},
    )
    check(
        "表格式来源原题",
        "- 原题：待填写" in _record_text("T", "index.tex", "测试", table_map.get(1)),
    )
    check(
        "册相对路径与全书语言",
        table_map.get(4) == {"pdf": "vol-e.pdf", "note": "", "lang": "英文"},
    )
    check("原书章映射优先", read_source_map(table + "\n" + source).get(2) == smap[2])
    check("分册占位无来源", read_source_map(table.split("| C01", 1)[0]) == {})

    with tempfile.TemporaryDirectory() as td:
        mat = Path(td) / "Materials"
        created, _ = build(mat, entries, "TST", smap, dry=False, log=lambda *_: None)
        rec = (mat / "C01/S01/N01/record.md").read_text(encoding="utf-8")
        order = [
            ln.split("：")[0][2:] for ln in rec.splitlines() if ln.startswith("- ")
        ]
        want = [
            "TeX",
            "PDF 页序号",
            "印刷页码",
            "印作",
            "证明位置与待补事项",
            "待核对问题",
            "来源PDF",
            "章级来源",
        ]
        check("record 字段顺序", order == want, " / ".join(order))
        check("record 印作", "- 印作：item a" in rec)
        check("record 台号前缀", "# TST-C01-S01-N01 处理记录" in rec)
        rev = (mat / "C01/S01/review.md").read_text(encoding="utf-8")
        check(
            "review 表头",
            rev.splitlines()[0] == "| " + " | ".join(_REVIEW_COLUMNS) + " |",
        )
        check("review 行", "| TST-C01-S01-N02 | 2_item_b |" in rev)
        check("书级附录", (mat / "A01/N01/record.md").is_file())
        check("章直挂目", (mat / "C02/N01/record.md").is_file())
        check("章直挂目不建节目录", not (mat / "C02/S01").exists())

        created2, skipped2 = build(
            mat, entries, "TST", smap, dry=False, log=lambda *_: None
        )
        check(
            "幂等",
            created2 == [] and len(skipped2) >= len(created),
            f"第二次新建 {len(created2)} 项",
        )

        import shutil

        shutil.rmtree(mat / "C01/S01/N01/images")
        (mat / "C01/S01/review.md").unlink()
        filled, _s, manual = fill_existing(mat, "TST", log=lambda *_: None)
        check(
            "补齐只补缺口",
            sorted(filled) == ["C01/S01/N01/images/.gitkeep", "C01/S01/review.md"],
            ", ".join(filled),
        )
        check("补齐无人工项", manual == [])

    print(
        "自检",
        "通过" if not fails else "不通过",
        f"（{len(entries)} 目）" if not fails else "：" + "；".join(fails),
    )
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(self_test())
