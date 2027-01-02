#!/usr/bin/env python3
"""outline_tool.py — 大纲 md 的创建 / 导出 / 校验。

`new_note.py` 按 Markdown 大纲建笔记骨架；
本工具负责**把大纲本身弄出来**，
三个入口：

    1. 新建大纲   —— 粘一份「缩进清单」，转成规范的大纲 md
    2. 导出大纲   —— 读现有笔记的 main.tex / index.tex 链，反推出大纲 md
    3. 校验大纲   —— 读一份 md，报错并预览它会生成哪些文件

用法：
    python outline_tool.py                      # 面板
    python outline_tool.py --check <大纲.md>     # 只校验（不弹提问）
    python outline_tool.py --check <大纲.md> --write-levels   # 顺手把推断的 levels 写进 md
    python outline_tool.py --export <笔记目录> [输出.md]
    python outline_tool.py --from-text <清单.txt> [输出.md]    # 层级按层数自动推断

大纲 md 里 `levels:` 怎么写的规范，见 new_note.py 的模块文档与
WorkingTools/README.md；
本工具不重复实现解析，直接 `import new_note` 复用（同一目录，
两个脚本共享一套规则）。
"""

import os
import re
import subprocess
import sys
from pathlib import Path

_TOOL_DIR = Path(__file__).resolve().parent  # <程序目录>/tools/outline_tool/
_TOOLS_DIR = _TOOL_DIR.parent  # <程序目录>/tools/
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app_paths import workspace as _workspace  # noqa: E402 —— 路径见 app_paths

_WORKSPACE = _workspace()  # 工作区根

# 复用 new_note.py 的解析与生成规则（同一套，别抄两份）
sys.path.insert(0, str(_TOOLS_DIR / "new_note"))
import materials as materials  # noqa: E402 —— 附录判据与编号规则在 materials.py
import new_note as new_note  # noqa: E402

_INPUT_RE = re.compile(r"^\s*%?\s*\\input\{(.+?)\}\s*(?:%.*)?$")
_CMD_RE = re.compile(
    r"\\(part|chapter|appendixchapter|section|subsection"
    r"|appendixsubsection|subsubsection)"
    r"\*?\{([^}]*)\}"
)
#: 模板自定义命令。别名按**目录结构里的位置**给，
#: 而不是按它在正文里的渲染层级：
#: 附录目录本身就是章下的一个子目录，所以 `\appendixchapter` 归到
#: section 位、
#: 它下面的 `\appendixsubsection` 归到 subsection 位（对应
#: chapter,section,subsection 体系）。
_ALIAS = {"appendixchapter": "section", "appendixsubsection": "subsection"}

#: 导出时不算正文脉络的目录（小结、图表、习题）。附录不在此列。
_SCAN_SKIP_DIRS = {"Summary", "Figures", "Exercise", "Materials", "Preface"}


def _cmd_name(name):
    return _ALIAS.get(name, name)


def _find_title(tex_path, want):
    """在文件里找第一个「命令名 == want」的标题，
    返回标题文本（找不到返回空串）。

    两个判断都不能少：
      · 遇到比 want **更深**的命令就放弃 —— 说明本层标题不在这个文件里，
        否则会把正文里的 `\\subsection{...}`
        当成标题（导出真实笔记时踩过）；
      · 不因「正文行」而停 —— 真实笔记里有把节引言写在标题之前的写法。
    """
    if not tex_path or not tex_path.is_file():
        return ""
    want_depth = new_note.SECTION_CMDS.index(want)
    for ln in tex_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not ln.strip() or ln.strip().startswith("%"):
            continue
        for match in _CMD_RE.finditer(ln):
            name = _cmd_name(match.group(1))
            if name == want:
                return match.group(2).strip()
            if new_note.SECTION_CMDS.index(name) > want_depth:
                return ""
    return ""


def _find_title_before_inputs(tex_path, want):
    """同上，但只看 `\\input` 之前的部分 —— 目录层常把标题写在 index.tex
    顶部。
    """
    if not tex_path.is_file():
        return ""
    want_depth = new_note.SECTION_CMDS.index(want)
    for ln in tex_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not ln.strip() or ln.strip().startswith("%"):
            if re.match(r"^\s*%\s*\\input\b", ln):  # 被注释掉的 \\input 也算界
                return ""
            continue
        if re.match(r"^\s*\\input\b", ln):
            return ""
        for match in _CMD_RE.finditer(ln):
            name = _cmd_name(match.group(1))
            if name == want:
                return match.group(2).strip()
            if new_note.SECTION_CMDS.index(name) > want_depth:
                return ""
    return ""


def _first_leaf_tex(note, rel):
    """该目录子树里第一个叶子文件的路径（没有就 None）。"""
    idx = note / rel / "index.tex"
    if not idx.is_file():
        return None
    for ln in idx.read_text(encoding="utf-8", errors="replace").splitlines():
        match = _INPUT_RE.match(ln)
        if not match:
            continue
        target = re.sub(r"^\./", "", match.group(1))
        if target.endswith("/index"):
            return _first_leaf_tex(note, target[: -len("/index")])
        return note / f"{target}.tex"
    return None


def _scan_note(note, rel, level, warnings=None):
    """只按 \\input 的形状搭出结构（不读标题），每个节点带上 rel
    与是否叶子。

    `Summary/`（小结）、`Figures/`、`intro.tex`（层内导引）
    不是正文脉络的一部分：
    跟着 `\\input` 会把它们算成目录层，层数与 `levels`
    随之多出一级（积分论曾被算成
    四层）。附录不跳过，它是正文。
    """
    idx = note / rel / "index.tex"
    nodes = []
    if not idx.is_file():
        return nodes
    for number, ln in enumerate(
        idx.read_text(encoding="utf-8", errors="replace").splitlines(), 1
    ):
        match = _INPUT_RE.match(ln)
        if not match:
            # 单个静态输入后跟排版字符时仍保留目标，同时提示核对原行。
            match = re.fullmatch(
                r"\s*%?\s*\\input\{([^{}]+)\}\s*[^%\\{}\s]+\s*(?:%.*)?", ln
            )
            if match and warnings is not None:
                warnings.append(
                    f"{rel}/index.tex:{number} 输入命令后有额外字符，请核对"
                )
        if not match:
            continue
        target = re.sub(r"^\./", "", match.group(1))
        stem = target[: -len("/index")] if target.endswith("/index") else target
        base = Path(stem).name
        if (
            base in _SCAN_SKIP_DIRS
            or base == "intro"
            or base.startswith("_")
            or base.startswith(".")
        ):
            continue
        if target.endswith("/index"):
            srel = stem
            nodes.append(
                {
                    "name": Path(srel).name,
                    "_rel": srel,
                    "_leaf": False,
                    "label": "",
                    "children": _scan_note(note, srel, level + 1, warnings),
                }
            )
        else:
            nodes.append(
                {
                    "name": Path(target).name,
                    "_rel": target,
                    "_leaf": True,
                    "label": "",
                    "children": [],
                }
            )
    return nodes


def _first_title_any(tex_path, before_inputs=False):
    """文件里第一条标题命令（不论什么命令），返回 (命令名, 标题)。没有就
    (\"\", \"\")。

    只用于诊断：查不到期望命令时，把「文件里其实写的是什么」告诉用户。
    """
    if not tex_path or not tex_path.is_file():
        return "", ""
    for ln in tex_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not ln.strip() or ln.strip().startswith("%"):
            continue
        if before_inputs and re.match(r"^\s*\\input\b", ln):
            return "", ""
        match = _CMD_RE.search(ln)
        if match:
            return _cmd_name(match.group(1)), match.group(2).strip()
    return "", ""


def _fill_titles(note, node, level, levels, miss):
    """给节点补中译名：目录层先看自己的 index.tex，
    再看子树第一个叶子文件；
    叶子层看自己的文件。找不到就留空（md 里只写目录名）。
    """
    want = levels[level] if level < len(levels) else ""
    label = ""
    if want:
        if node["_leaf"]:
            label = _find_title(note / f"{node['_rel']}.tex", want)
        else:
            label = _find_title_before_inputs(note / node["_rel"] / "index.tex", want)
            if not label:
                label = _find_title(_first_leaf_tex(note, node["_rel"]), want)
    node["label"] = label
    if not label:
        seen, where = "", ""
        if want:
            if node["_leaf"]:
                seen, _ = _first_title_any(note / f"{node['_rel']}.tex")
                where = f"{node['_rel']}.tex"
            else:
                seen, _ = _first_title_any(
                    note / node["_rel"] / "index.tex", before_inputs=True
                )
                where = f"{node['_rel']}/index.tex"
        if seen and seen != want:
            miss.append(f"{where} 里是 \\{seen}，本层应为 \\{want}")
        else:
            miss.append(f"{node['_rel']}（层{level + 1}，文件里没有标题）")
    for child in node["children"]:
        _fill_titles(note, child, level + 1, levels, miss)
    node.pop("_rel", None)
    node.pop("_leaf", None)
    return node


def _top_cmds_from_main(note):
    """从 main.tex 的正文主体里读 [(命令, 标题), \\input 路径, 是否被 %
    注释掉, ...]。

    **`%` 注释掉的章照样收** —— 导出的是「计划」，笔记里用 `%`
    关掉的多半是还没写的章，
    正是新笔记蓝本里需要的；报告时单独提示条数。
    """
    main = Path(note) / "main.tex"
    if not main.is_file():
        return []
    text = main.read_text(encoding="utf-8", errors="replace")
    i, j = text.find("\\mainmatter"), text.find("\\backmatter")
    seg = text[i:j] if i >= 0 and j > i else text
    out, last = [], None
    for ln in seg.splitlines():
        commented = ln.strip().startswith("%")
        for match in _CMD_RE.finditer(ln):
            last = (_cmd_name(match.group(1)), match.group(2).strip())
        match = _INPUT_RE.match(ln)
        if match:
            out.append((last, re.sub(r"^\./", "", match.group(1)), commented))
            last = None
    return out


def export_note(note):
    """导出笔记 → （树，levels，警告列表）。

    层级模式按**结构**推：最外层命令取自 main.tex，其余按 LaTeX
    章节命令的固定次序
    （part → chapter → section → subsection …）顺延到最大层数 ——
    不去「投票」各层读到
    什么命令，那会被「叶子没有自己的标题」这类写法带偏。
    """
    note = Path(note)
    warn, miss = [], []
    tops = _top_cmds_from_main(note)
    if not tops:
        raise new_note.OutlineError(
            "main.tex 的正文主体里没找到「标题命令 + \\input」对"
        )

    branches = []
    for cmd_pair, rel, commented in tops:
        if not rel.endswith("/index"):
            raise new_note.OutlineError(f"正文主体里的 \\input 不是目录：{rel}")
        srel = rel[: -len("/index")]
        branches.append((cmd_pair, srel, _scan_note(note, srel, 1, warn), commented))

    depth = max(1 + new_note.tree_depth(kids) for _cp, _rel, kids, _c in branches)
    for _cp, srel, kids, _c in branches:
        value = 1 + new_note.tree_depth(kids)
        if value != depth:
            warn.append(
                f"{Path(srel).name} 只有 {value} 层（其余分支 {depth} 层），"
                f"导出时该分支按现有深度结束，不补空标题"
            )

    top_cmd = tops[0][0][0] if tops[0][0] else ""
    if not top_cmd:
        warn.append("main.tex 里没有标题命令，层级序列按 chapter 起算")
        idx0 = 1
    else:
        idx0 = new_note.SECTION_CMDS.index(top_cmd)
    if idx0 + depth > len(new_note.SECTION_CMDS):
        raise new_note.OutlineError(f"层数 {depth} 超出 LaTeX 章节层级上限")
    levels = new_note.SECTION_CMDS[idx0 : idx0 + depth]
    warn.append(f"层级模式按结构推断为 {', '.join(levels)}，请核对")

    off = sum(1 for _cp, _rel, _k, item in branches if item)
    if off:
        warn.append(
            f"有 {off} 个顶层节点在 main.tex 里被 % 注释掉（未启用），已一并保留"
        )

    # 章直挂目：比最深分支浅一层、且子节点全是叶子的章。写进 md 头部的
    # `direct:`，
    # 否则导出的 md 拿回去建书时，这些章会被当成还有一层节，Materials
    # 编号随之错位。
    direct, item, flags = [], 0, []
    for _cp, srel, kids, _c in branches:
        if materials.is_appendix(Path(srel).name):
            flags.append(False)
            continue
        item += 1
        is_direct = bool(
            1 + new_note.tree_depth(kids) < depth
            and kids
            and all(not k["children"] for k in kids)
        )
        flags.append(is_direct)
        if is_direct:
            direct.append(item)
    if direct:
        warn.append(
            f"第 {'、'.join(str(x) for x in direct)} 章比其余章少一层，"
            f"按章直挂目导出（md 头部写 direct:）"
        )

    tree = []
    for (cmd_pair, srel, kids, _c), is_direct in zip(branches, flags):
        # 章直挂目的子节点是目（最深一级），标题命令按最深一层读，
        # 否则读不到中译名
        lvl = depth - 1 if is_direct else 1
        for child in kids:
            _fill_titles(note, child, lvl, levels, miss)
        tree.append(
            {
                "name": Path(srel).name,
                "label": cmd_pair[1] if cmd_pair else "",
                "children": kids,
            }
        )

    if miss:
        warn.append(
            f"{len(miss)} 处没读到中译名（md 里只写目录名）："
            + "、".join(miss[:5])
            + ("…" if len(miss) > 5 else "")
        )
    unnumbered = _count_unnumbered(tree)
    if unnumbered:
        warn.append(
            f"{unnumbered} 处目录名原本没有编号前缀；"
            f"除附录外，这些名字进 md 后新建笔记时会被自动补号"
        )
    return tree, levels, warn, direct


def _count_unnumbered(nodes):
    value = 0
    for node in nodes:
        if not re.match(r"^\d+_", node["name"]) and not materials.is_appendix(
            node["name"]
        ):
            value += 1
        value += _count_unnumbered(node["children"])
    return value


def _clear():
    try:
        subprocess.run(
            ["cmd", "/c", "cls"] if os.name == "nt" else ["clear"], check=False
        )
    except Exception:
        print("\n" * 40)


def _pause():
    print()
    try:
        input("按回车返回…")
    except (EOFError, KeyboardInterrupt):
        pass


def _ask(prompt, default=""):
    hint = f"（回车＝{default}）" if default else ""
    try:
        ans = input(f"  {prompt}{hint}：").strip()
    except (EOFError, KeyboardInterrupt):
        return None
    return ans or default


# 写 md


def render_md(tree, levels, name="", template="", comment="", direct=()):
    """把树渲染成大纲 md 文本（层级用 Markdown 标题；`direct`
    写章直挂目）。
    """
    lines = ["---"]
    if name:
        lines.append(f"name: {name}")
    if template:
        lines.append(f"template: {template}")
    lines.append(f"levels: {', '.join(levels)}")
    if direct:
        lines.append("direct: " + ", ".join(str(x) for x in direct))
    lines.append("---")
    lines.append("")
    if comment:
        lines.append("<!--")
        lines.extend(comment.splitlines())
        lines.append("-->")
        lines.append("")

    def walk(node, depth):
        head = "#" * depth
        body = f"{node['name']} | {node['label']}" if node["label"] else node["name"]
        lines.append(f"{head} {body}")
        for child in node["children"]:
            walk(child, depth + 1)

    for node in tree:
        walk(node, 1)
    return "\n".join(lines) + "\n"


def _write_md(path, text):
    """写 md（顺带建父目录）。目标已存在且内容不同时，先把旧文件留成
    .bak。
    """
    value = Path(path)
    try:
        value.parent.mkdir(parents=True, exist_ok=True)
        if value.is_file():
            try:
                old = value.read_text(encoding="utf-8", errors="replace")
            except OSError:
                old = None
            if old is not None and old != text:
                try:
                    value.replace(value.with_name(value.name + ".bak"))
                    print(f"  · 原文件已备份为 {value.name}.bak")
                except OSError:
                    pass
        value.write_text(text, encoding="utf-8", newline="")
    except OSError as error:
        print(f"  × 写不进去：{error}")
        return None
    return value.resolve()


def _save(path, text, prefix=""):
    """写 + 报一行。写失败返回 None。"""
    resolved = _write_md(path, text)
    if resolved:
        print(f"{prefix}已写入 {resolved}")
    return resolved


# 三个入口


def _read_skeleton():
    """读一段缩进清单（目录名 | 中译名）。"""
    print("  每行 `目录名 | 中译名`（中译可省），用**缩进**表示层级；")
    print("  单独一行 `END` 结束，直接回车＝放弃。示例：")
    print("      Modules_over_Rings | 环上的模")
    print("        Basic_definitions | 基本定义")
    print("          Modules | 模")
    print()
    lines = []
    while True:
        try:
            ln = input("  > ")
        except (EOFError, KeyboardInterrupt):
            break
        if ln.strip().upper() == "END":
            break
        if not ln.strip() and not lines:
            break
        lines.append(ln)
    return "\n".join(lines)


def _entry_new():
    print("=" * 64)
    print("  新建大纲（缩进清单 → 规范 md）")
    print("=" * 64)
    print()
    print("  先把大纲列出来（下一步）。层级模式不用你记，脚本会按清单的层数推断，")
    print("  连同 `levels:` 一起写进 md 头部 —— 事后想改，直接编辑那一行即可。")
    print()
    text = _read_skeleton()
    if not text.strip():
        print("  已取消。")
        return
    try:
        tree = new_note.parse_indent_outline(text)
    except new_note.OutlineError as error:
        print(f"  × {error}")
        return

    levels, why = new_note.infer_levels(tree)
    if levels is None:
        print(f"  × {why}")
        print("    调整清单的层数后重试，或直接手写 md 并在头部写一行 levels: …")
        return
    print(
        f"\n  按结构（{new_note.tree_depth(tree)} 层）推断层级：{new_note.describe_levels(levels)}"
    )
    print(f"  依据：{why}")

    name = _ask("\n笔记名（写进 md 的 name，可回车跳过）", "")
    out = _ask("输出路径", str(_WORKSPACE / f"{name or 'outline'}.md"))
    if not out:
        print("  已取消。")
        return
    path = _write_md(out, render_md(tree, levels, name=name))
    if not path:
        return
    print(f"\n  √ 已写入 {path}")
    print(f"    头部已写上 `levels: {', '.join(levels)}`；要换层级就改这一行")
    print("    （可用简写名 textbook / textbook-part / two-level / article / grouped，")
    print("      或按由外到内列命令、用 `-` 表示该层只作分组）")
    files = new_note.content_files(tree, levels)
    print(f"  它会生成 {len(files)} 个文件：")
    for file in files[:12]:
        print(f"      {file}")
    if len(files) > 12:
        print(f"      ……（其余 {len(files) - 12} 个）")
    print(
        f"\n  接着可以：python new_note.py {name or '<笔记名>'} " f'--outline "{path}"'
    )


def _entry_export():
    root = new_note.notes_root()
    if not root:
        print("  × 未找到笔记根目录")
        return
    notes = [
        item
        for item in sorted(root.iterdir())
        if item.is_dir()
        and (item / "main.tex").is_file()
        and not item.name.startswith(".")
        and "Archieved" not in item.name
    ]
    if not notes:
        print(f"  × {root} 下没有找到笔记")
        return

    print("=" * 64)
    print("  从现有笔记导出大纲")
    print("=" * 64)
    print(f"  笔记根目录：{root}\n")
    for i, item in enumerate(notes, 1):
        print(f"    {i}. {item.name}")
    print("    0. 返回\n")
    try:
        ans = input("  选择笔记编号：").strip()
    except (EOFError, KeyboardInterrupt):
        return
    if not ans.isdigit() or not (1 <= int(ans) <= len(notes)):
        return
    note = notes[int(ans) - 1]

    print()
    try:
        tree, levels, warn, direct = export_note(note)
    except new_note.OutlineError as error:
        print(f"  × {error}")
        return
    print(f"  层级模式：{', '.join(levels)}")
    print(
        f"  顶层节点：{len(tree)} 个，共 {len(new_note.content_files(tree, levels))} 个文件"
    )
    for word in warn:
        print(f"  ! {word}")

    out = _ask("\n输出路径", str(_WORKSPACE / f"{note.name}_outline.md"))
    if not out:
        print("  已取消。")
        return
    comment = (
        "由 outline_tool.py 从现有笔记导出。\n"
        "中译名读不到的地方会只留目录名，请按需补全后再用。"
    )
    path = _write_md(
        out, render_md(tree, levels, name=note.name, comment=comment, direct=direct)
    )
    if not path:
        return
    print(f"\n  √ 已写入 {path}")
    # 回读校验：导出的 md 必须能重新解析出同一棵树
    try:
        meta, tree2, levels2 = new_note.read_outline_file(path)
        same = levels2 == levels and [
            item for item in new_note.content_files(tree2, levels2)
        ] == [item for item in new_note.content_files(tree, levels)]
        print(f"  回读校验：{'一致 √' if same else '不一致 ×（请检查中译名与层级）'}")
    except new_note.OutlineError as error:
        print(f"  回读校验失败：{error}")


def _entry_check(path=None, interact=True, fix=False):
    """校验一份大纲 md。返回 0 = 完全没问题；1 = 有需要你处理的地方。

    `interact`：面板里为真（缺 levels / 层数不符时会问「用不用推断值、
    要不要写回 md」）；
    命令行里一律为假 —— 只给结论与改法，不弹提问。
    `fix`：命令行加 `--write-levels` 时为真，直接把推断/修正后的 levels
    写进 md。
    """
    if not path:
        path = _ask("大纲 md 路径")
    if not path:
        return 1
    value = Path(path)
    print("=" * 64)
    print(f"  校验 {value}")
    print("=" * 64)
    try:
        meta, tree, levels = new_note.read_outline_file(value)
        text = Path(value).read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        print(f"  × 读不到：{error}")
        return 1
    except new_note.OutlineError as error:
        print(f"  × {error}")
        return 1
    if not tree:
        print("  × 大纲里没有任何标题")
        return 1

    todo = 0
    depth = new_note.tree_depth(tree)
    if not levels or len(levels) != depth:
        if interact:
            levels = new_note.resolve_levels_for_md(value, meta, tree, interact=True)
            if not levels:
                print("  （改好 md 后再校验一次即可）")
                return 1
        else:
            cand, why = new_note.infer_levels(tree, text)
            if cand is None:
                print(f"  × {why}")
                return 1
            print(
                f"  ! {'md 里没写 levels' if not levels else 'md 写的 levels 与结构不符'}"
            )
            print(f"    按结构（{depth} 层）推断为：{new_note.describe_levels(cand)}")
            print(f"    依据：{why}")
            if fix:
                ok, info = new_note.set_levels_in_md(value, cand)
                print(f"    {'√' if ok else '×'} {info}")
                todo = 0 if ok else 1
            else:
                print(f"    要固定就改 md 头部那行为：levels: {', '.join(cand)}")
                print("    （也可以加 --write-levels 让脚本代写）")
                todo = 1
            levels = cand
    bad = new_note.check_depth(tree, levels)
    if bad:
        print(f"  × {bad}")
        return 1

    if not todo:
        print("  √ 格式正确")
    else:
        print("  —— 以下预览按推断的层级给出 ——")
    print(f"  元信息   ：{meta if meta else '（无）'}")
    print(f"  层级模式 ：{new_note.describe_levels(levels)}")
    print(
        f"  结构     ：{len(tree)} 个顶层节点 / {len(new_note.content_files(tree, levels))} 个文件"
    )
    print()
    for item in new_note.content_files(tree, levels):
        print(f"    {item}")
    return todo


# 面板


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    argv = sys.argv[1:]
    OPT_NAMES = ("--check", "--export", "--from-text", "--levels")

    def opt(name):
        i = argv.index(name) if name in argv else -1
        return argv[i + 1] if 0 <= i < len(argv) - 1 else None

    def positional():
        """剩下的自由参数（要剔掉被各选项吃掉的值，
        否则会把它当成输出路径）。
        """
        consumed = {
            value for value in (opt(item) for item in OPT_NAMES) if value is not None
        }
        return [
            item for item in argv if not item.startswith("--") and item not in consumed
        ]

    # 选项后缺值时不能把 None 往下传：那会掉进交互提问或抛 TypeError
    for name in OPT_NAMES:
        if name in argv and opt(name) is None:
            print(f"× {name} 后面缺少参数值")
            return 1

    if "--check" in argv:
        # 命令行一律不弹提问：只给结论与改法；加 --write-levels 才动 md
        return _entry_check(
            opt("--check"), interact=False, fix="--write-levels" in argv
        )
    if "--export" in argv:
        note = opt("--export")
        try:
            tree, levels, warn, direct = export_note(note)
        except (new_note.OutlineError, TypeError) as error:
            print(f"× {error}")
            return 1
        rest = positional()
        out = rest[0] if rest else str(_WORKSPACE / f"{Path(note).name}_outline.md")
        for item in warn:
            print(f"! {item}")
        _save(
            out,
            render_md(tree, levels, name=Path(note).name, direct=direct),
            prefix="√ ",
        )
        return 0
    if "--from-text" in argv:
        src = opt("--from-text")
        if not src or not Path(src).is_file():
            print(f"× 找不到清单文件：{src}")
            return 1
        spec = opt("--levels")
        try:
            levels = new_note.resolve_levels(spec) if spec else None
        except new_note.OutlineError as error:
            print(f"× {error}")
            return 1
        text = Path(src).read_text(encoding="utf-8", errors="replace")
        try:
            tree = new_note.parse_indent_outline(text)
        except new_note.OutlineError as error:
            print(f"× {error}")
            return 1
        if levels is None:
            levels, why = new_note.infer_levels(tree)
            if levels is None:
                print(f"× {why}")
                print("  先调整清单的层数，或直接手写 md 并在头部写一行 levels: …")
                return 1
            print(
                f"按结构（{new_note.tree_depth(tree)} 层）推断层级："
                f"{new_note.describe_levels(levels)}（{why}）"
            )
        bad = new_note.check_depth(tree, levels)
        if bad:
            print(f"× {bad}")
            return 1
        rest = positional()
        out = rest[0] if rest else str(_WORKSPACE / "outline.md")
        _save(out, render_md(tree, levels), prefix="√ ")
        return 0

    while True:
        _clear()
        print("=" * 64)
        print("  大纲工具（创建 / 导出 / 校验）")
        print("=" * 64)
        print("    1. 新建大纲：粘缩进清单 → 规范 md")
        print("    2. 从现有笔记导出大纲")
        print("    3. 校验大纲（并预览会生成哪些文件）")
        print("    0. 退出")
        print("=" * 64)
        try:
            chapter = input("\n  选择（回车退出）: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not chapter or chapter == "0":
            break
        _clear()
        if chapter == "1":
            _entry_new()
        elif chapter == "2":
            _entry_export()
        elif chapter == "3":
            _entry_check()
        else:
            continue
        _pause()

    _clear()
    return 0


if __name__ == "__main__":
    sys.exit(main())
