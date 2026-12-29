#!/usr/bin/env python3
r"""new_note.py — 从模板创建一本新笔记。

把「开始一本新笔记」的一串手工操作收敛成一步：复制骨架 → 按 Markdown
大纲生成
`Content/` 骨架 → `git init` → 装提交前钩子 → 首次提交 →（可选）
建远程并推送。

`git init` 之后会自动把 `check_sensitive/pre-commit` 装进新仓库，
把「提交前本机信息扫描」
一并带过去。钩子沿仓库祖先目录查找项目检查入口，扫描未完成时中止提交。

**不带参数运行会进入交互式引导**（推荐，从总面板进来就是这条路）：
依次询问笔记名、
模板、是否建远程、大纲 md 文件，然后给出确认预览。

用法
----
    python new_note.py                        # 交互式引导
    python new_note.py <笔记名>                # 只建本地仓库（不生成章节骨架）
    python new_note.py <笔记名> --push         # 同时建 GitHub 远程并推送
    python new_note.py <笔记名> --template <目录>
    python new_note.py <笔记名> --outline <大纲.md>  # 按 md 大纲生成骨架
    python new_note.py <笔记名> --outline <大纲.md> --levels textbook
    python new_note.py <笔记名> --outline <大纲.md> --intro --summary
    python new_note.py <笔记名> --dry-run      # 只显示将要做什么
    python new_note.py --materials <笔记>       # 给已有笔记补 Materials 骨架（只补缺）
    python new_note.py --materials <笔记> --dry-run   # 先看会补什么
    python new_note.py --self-test            # 资料骨架的自检

大纲 md 的写法
--------------
文件头是可省的元信息块（`---` 包围、`键: 值`），随后用
**Markdown 标题的层级**表示
目录层级：最浅的一层就是最外层，`#` / `##` / `###` … 依次往下，行内用
`|` 分隔
「目录名」与「中译名」（中译名可省，省了就退用目录名）：

    ---
    name: MyNote
    template: Math-Note
    levels: chapter, section, subsection
    direct: 1
    abbreviation: ABC
    ---

    # Description_of_Formal_Mathematic | 数学的形式化描述
    ## Terms_and_relations | 项与关系
    ### Terms | 项
    ### Formative_constructions | 合式构造

元信息块里可写的键：`name`（笔记名）、`template`（模板目录名）、
`levels`（层级命令）、
`direct`（章直挂目的章号，见下）、`abbreviation`（书籍缩写）。

章直挂目与附录（direct）
------------------------
书上有「该章没有 §、目直接挂章」的情形（积分论第 I 章），以及书级附录。
两件事都靠结构
表达，不靠猜：

- `direct: 1, 3` —— 第 1、3 章（顶层节点序号，1 起，不计附录）
  的目直接挂在章下：
  `Content/<章>/<k>_<目>.tex`，资料编号随之变成
  `Materials/C01/N01`（没有 `S##`）。
- 顶层节点名以 `Appendix` 开头 —— 书级附录，
  目平铺在它下面（`Materials/A01/N01`）；
  章内附录写作该章的一个子目录（`Content/<章>/Appendix_<Title>/`），
  资料编号是
  `Materials/C##/A##/N01`。
- 附录目录**不补编号前缀**（规范：`Appendix_<Title>`，
  排在该章最后一节之后）。

层级命令（levels）
------------------
**写在 md 头部**（`levels: …`），工具不会另外问你。它决定每层目录用哪个
LaTeX 标题
命令：命令按**由外到内**排列，必须是 LaTeX 章节命令的合法递降，
管几个命令就是几层
目录；末层是 `.tex` 文件，前面各层是目录。

    levels: chapter, section, subsection # 1 级 \chapter、2 级
    \section、3 级 \subsection

也可以写下面这些简写名：

| 简写名          | 等价于                                | 适用                            |
|-----------------|---------------------------------------|---------------------------------|
| `textbook`      | `chapter, section, subsection`        | 常见教材：层1 目录＝章（默认写法）|
| `textbook-part` | `part, chapter, section, subsection`  | 分「部」的大部头                |
| `two-level`     | `chapter, section`                    | 两层：讲义 / 小册子             |
| `article`       | `section, subsection`                 | 文章式：不分章                  |
| `grouped`       | `chapter, -, section`                 | 中间层只作分组、不产生标题      |

「部分-章-节」这类以 `\part` 开头的序列没有简写名，直接照写命令即可
（`levels: part, chapter, section`）。

`-` 表示「这一层只作分组、不产生标题」：

    levels: part, chapter, section, subsection
    levels: chapter, -, section          # ＝ grouped

**不写 levels 也能跑**：脚本按标题层数推一个最接近的（1 层→`section`、2
层→`chapter,
section`、3 层→`chapter, section, subsection`、4 层及以上→`part`
起顺延），交互式会问
一句「用不用 / 要不要代写进 md」，命令行则打印推断值并提示怎么写进 md。
**写了但与结构
层数不符**时同理：会告诉你按结构应该是什么，让你决定改 md 还是照推断走。
层数实在凑不出
合法序列时，才会请你改 md。（`--levels` 可以命令行覆盖，一般用不着。）

标题命令的落点（本模板系既有约定）：

    main.tex \chapter{层1中译} 之类 ＋ 紧跟其 \input
    Content/<层1>/index.tex           只有 \input（指向各层2）
    Content/<层1>/<层2>/index.tex     只有 \input（指向各层3）
    Content/…/<层3>.tex \section{层2中译} ＋ \subsection{层3中译}
                                      （层2 的标题写在「它第一个子项的第
                                      一个叶子」里）

其余规则：

- **最外层的标题命令写在 `main.tex` 里**（`\chapter{…}` 与它的 `\input`
  配成一对），
  与现有笔记的 main.tex 完全一致；层2 及更深层的标题写进内容文件。
- **编号自动补**：目录名里不用手写 `1_`，脚本按出现顺序补；写了 `3_xxx`
  就照用。
- 目录名限 ASCII（字母/数字/下划线/连字符），中文只出现在 `|` 右侧。
- 某层节点下面没有更细的标题时，它的标题写进**该层自己的
  index.tex**（占位，便于先建骨架）。
- 标题层级数必须与 levels 的命令数相同，且不能跳级（`#` 之后只能接
  `##`）。

导引与小结（可选）
------------------
`--intro` / `--summary` 让骨架按模板（Math-Note）的既有约定带上这两样，
**默认都不带**：

    Content/<层1>/intro.tex \section*{本章导引} ＋ \phantomsection ＋
    \addcontentsline
    Content/<层1>/Summary/index.tex \section{本章小结} ＋ \input 导引 ＋
    \input 条目
    Content/<层1>/<层2>/Summary/…       \subsection{本节小结} ＋ …

- **导引**只加在最外层（章 / 节），**小结**加在所有**会产生目录**的层
  （末层是 .tex 文件，不加）。
- 小结自己是**下一级**的编号标题，小结内部的导引与条目再降一级（带 `*`
  与不带 `*` 区分）——
  所以节的小结用到 `\subsubsection`，与正文只到 `\subsection` 不冲突。
- 两个标题都是辅助线索：导引用无编号标题 ＋ `\addcontentsline`
  手工进目录。
- 新文件里留一行 `%` 注释写「这一节该写什么」，不占版面。
- 对应的 `\input` 会插进该层 index.tex：导引在**第一条 `\input` 之前**，
  小结在**附录之前**（没有附录就接在最后一条 `\input` 之后）。

对**已有的笔记**做同样的调整，走工具面板的「笔记工具 (note_tools.py) →
补导引与小结」：
它扫描 `Content/` 现有结构、按层推断层级命令，只补缺、不覆盖已有文件，
可以反复跑。

资料骨架（Materials）
---------------------
模板带 `Source.md` 时，建笔记会同时建 `Materials/`。编号与 md
的写法一律照
`.workbuddy/refs/REF-content-materials.md`，实现在 `materials.py`：

    Materials/C01/S01/N01/{images,body.md,proof.md,record.md}   章-节-目
    Materials/C01/N01/{…} 章直挂目（书上无 §）
    Materials/C01/A01/N01/{…}                                   章内附录
    Materials/A01/N01/{…}                                       书级附录
    Materials/C01/S01/review.md                                 一节一表

- `record.md` 的 TeX 路径与标题来自大纲。`Source.md` 的「分册」
  表提供册路径，旧版「覆盖」
  条目提供原书章与笔记章的映射。页码没有依据时写「待填写」，
  法文来源补一行 `原题：待填写`。
- `<缩写>_Content.md` 由 `.workbuddy/tools/book/content_catalog.py`
  从台账生成；无大纲时也生成空清单。
- 只补缺失：已存在的 `record.md`、`review.md`、`body.md` 一律不动，
  可以反复跑。
- `--materials <笔记>` 对已有笔记补骨架（每目 `images/`、每节
  `review.md`、重生成 Content.md），
  不新建 `record.md` —— 没有台账就不知道 TeX 路径，
  补了会把编号与正文绑错。
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import materials as materials  # noqa: E402 —— Materials 的编号与 md 写法只在 materials.py 里

#: 启动外部命令时不弹控制台窗口（GUI 子系统程序调控制台程序会弹黑窗）
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


_TOOL_DIR = Path(__file__).resolve().parent  # <程序目录>/tools/new_note/
_TOOLS_DIR = _TOOL_DIR.parent  # <程序目录>/tools/
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app_paths  # noqa: E402
from app_paths import workspace as _workspace  # noqa: E402 —— 路径见 app_paths

WORKSPACE = _workspace()  # 工作区根
_MANAGER_CONF = app_paths.conf_file("manager", "manager.conf")
HOOK_SRC = _TOOLS_DIR / "check_sensitive" / "pre-commit"

_COPY_FILES = [
    ".gitignore",
    ".gitattributes",
    "quiver.sty",
    "main.tex",
    "starter.tex",
    "README.md",
    "CHANGELOG.md",
    "Source.md",
    "commit.py",
    "commit.sh",
    "commit.md",
    "setup_mode.py",
    "setup_mode.md",
    "build.py",
    "symbols.md",
    "terminology.md",
    "template-guide.md",
    "writing-guide.md",
]
_COPY_DIRS = [
    "preamble",
    "config",
    "features",
    "Content",
    "ExerciseBook",
    "Figures",
    "docs",
    "examples",
    "tests",
]
_BOOK_FILES = (
    ".gitignore",
    ".gitattributes",
    "quiver.sty",
    "Source.md",
    "GLOSSARY.md",
    "commit.py",
    "commit.sh",
    "commit.md",
    "setup_mode.py",
    "setup_mode.md",
    "build.py",
)
_BOOK_DIRS = ("preamble", "config", "features")

_SKIP_NAMES = {"__pycache__"}
_SKIP_SUFFIX = {
    ".aux",
    ".log",
    ".out",
    ".toc",
    ".lof",
    ".lot",
    ".fls",
    ".fdb_latexmk",
    ".synctex.gz",
    ".xdv",
    ".listing",
    ".pdf",
    ".nav",
    ".snm",
    ".vrb",
}

# 层级模式

# LaTeX 章节命令，由外到内。levels 必须是它的**保持次序的子序列**，
# 否则 \\chapter 出现在 \\section 之后这类顺序错误会让编号彻底乱掉。
SECTION_CMDS = [
    "part",
    "chapter",
    "section",
    "subsection",
    "subsubsection",
    "paragraph",
    "subparagraph",
]

#: 层级预设：（命令序列，说明）。面板与报错提示都读这里，
#: 改预设只动这一处。
#: 以 `\part` 开头的序列（部分-章-节）不设简写名 ——
#: 需要时直接写命令序列。
_LEVEL_PRESETS = {
    "textbook": ("chapter,section,subsection", "常见教材：层1 目录＝章"),
    "textbook-part": ("part,chapter,section,subsection", "分「部」的大部头"),
    "two-level": ("chapter,section", "两层：讲义 / 小册子"),
    "article": ("section,subsection", "文章式：不分章"),
    "grouped": ("chapter,-,section", "中间层只作分组、不产生标题"),
}


class OutlineError(Exception):
    """大纲文件本身有问题（格式 / 层级 / 目录名），由调用方打印提示。"""


def _print_level_presets():
    print("  层级模式（levels）写在 md 头部，它决定每层目录用哪个 LaTeX 标题命令。")
    print("  写法是「由外到内」列命令，或写下面的简写名：")
    print()
    for name, (seq, desc) in _LEVEL_PRESETS.items():
        print(f"    {name:<14} = {seq:<36} {desc}")
    print()
    print("  例：md 头部加一行 `levels: chapter, section, subsection`（＝ textbook），")
    print("      意思是一级目录 \\chapter、二级 \\section、三级 \\subsection。")
    print("      `-` 表示该层只作分组、不产生标题命令。")
    print("  不写也行：脚本会按标题层数推一个最接近的，推不出才要你补。")


def resolve_levels(spec):
    """把 levels 字段（预设名 / 逗号命令序列）解析成命令列表。

    返回 [cmd, ...]，其中 `-` 表示该层不产生标题命令。
    """
    raw = (spec or "").strip()
    if not raw:
        raise OutlineError("没有指定层级模式 levels")
    if raw.lower() in _LEVEL_PRESETS:
        raw = _LEVEL_PRESETS[raw.lower()][0]
    cmds = [part.strip().lower() for part in raw.split(",") if part.strip()]
    if not cmds:
        raise OutlineError(f"levels 解析为空：{spec!r}")
    for cmd in cmds:
        if cmd == "-":
            continue
        if cmd not in SECTION_CMDS:
            raise OutlineError(
                f"不认识的章节命令 {cmd!r}；可用：{'、'.join(SECTION_CMDS)}（或用 `-` 表示分组层）"
            )
    pos = [SECTION_CMDS.index(cmd) for cmd in cmds if cmd != "-"]
    if pos != sorted(pos) or len(set(pos)) != len(pos):
        raise OutlineError(f"层级命令顺序不对（应由外到内、不重复）：{', '.join(cmds)}")
    # 跳过中间层属于合法写法（如 part → section），
    # 但连跳两层多半是笔误，提示一下
    seq = [cmd for cmd in cmds if cmd != "-"]
    for item, block in zip(seq, seq[1:]):
        if SECTION_CMDS.index(block) - SECTION_CMDS.index(item) > 2:
            print(f"  ! 层级跳跃：\\{item} 之后直接接 \\{block}，中间层级不会被使用")
    return cmds


# 层级模式的「读懂 / 推断 / 写回 md」

#: 按层数套用惯例起点（＝ SECTION_CMDS 的下标）：1 层→section，2 层与 3
#: 层→chapter 起
#: （章-节 / 章-节-小节），4 层及以上→part 起顺延。2、3 层给的正是
#: textbook 写法。
_LEVEL_START_BY_DEPTH = {1: 2, 2: 1, 3: 1, 4: 0}


def describe_levels(levels):
    """`part, chapter, section` → 带人话说明的一行。"""
    named = "、".join(
        f"{i} 级 \\{level}" for i, level in enumerate(levels, 1) if level != "-"
    )
    dash = [str(i) for i, level in enumerate(levels, 1) if level == "-"]
    out = ", ".join(levels) + (f"（{named}）" if named else "")
    if dash:
        out += f"；第 {'、'.join(dash)} 层只作分组、不产生标题"
    return out


def _levels_mentioned(text):
    """md 文本里**字面提到**的章节命令（如注释里写了 `\\chapter`），
    由外到内去重。

    模板自定义命令按它在目录结构里的位置折算：`\\appendixchapter` 归
    section 位、
    `\\appendixsubsection` 归 subsection 位 —— 与 outline_tool 的 ALIAS
    保持一致。
    """
    names = {
        (
            "section"
            if match.group(1) == "appendixchapter"
            else (
                "subsection"
                if match.group(1) == "appendixsubsection"
                else match.group(1)
            )
        )
        for match in re.finditer(
            r"\\(part|chapter|appendixchapter|section"
            r"|subsection|appendixsubsection|subsubsection)\b",
            text,
        )
    }
    return [item for item in SECTION_CMDS if item in names]


def infer_levels(tree, text=""):
    """按结构推一个「尽量匹配」的层级模式。返回（levels 或 None，
    依据说明）。

    None 表示确实推不出来（层数超出 LaTeX 章节层级上限），只能请用户改
    md。
    """
    depth = tree_depth(tree)
    if not depth:
        return None, "大纲里没有任何标题"
    if depth > len(SECTION_CMDS):
        return (
            None,
            f"标题有 {depth} 层，超过 LaTeX 章节层级上限（{len(SECTION_CMDS)} 个）",
        )

    mentioned = _levels_mentioned(text)
    if len(mentioned) == depth:
        return mentioned, f"md 文本里正好提到这 {depth} 个命令"

    start = _LEVEL_START_BY_DEPTH.get(depth, 0)
    levels = SECTION_CMDS[start : start + depth]
    if len(levels) != depth:
        return None, f"标题有 {depth} 层，凑不出合法的层级命令序列"
    return levels, f"按结构（{depth} 层）推断"


def set_levels_in_md(path, levels):
    """把 `levels:` 写进 md 头部（没有元信息块就补一个）。
    返回（是否成功，说明）。
    """
    value = Path(path)
    try:
        text = value.read_text(encoding="utf-8")
    except OSError as error:
        return False, f"读不到：{error}"
    line = "levels: " + ", ".join(levels)
    lines = text.splitlines()

    if lines and lines[0].lstrip("\ufeff").strip() == "---":
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if end is None:
            return False, "md 头部的 `---` 没有配对的结束标记，先手工补上"
        for k in range(1, end):
            if re.match(r"^\s*levels\s*:", lines[k]):
                lines[k] = line
                break
        else:
            lines.insert(end, line)
    else:
        lines = ["---", line, "---", ""] + lines

    try:
        value.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="")
    except OSError as error:
        return False, f"写不进去：{error}"
    return True, f"已把 `{line}` 写进 {value.name}"


def _ask_levels_choice():
    """采用推断值 / 写回 md / 先去改 md。返回
    'use' / 'write' / 'skip'。
    """
    while True:
        try:
            ans = input(
                "  采用这个层级？[Y] 用 / [w] 写进 md 再用 / [n] 先去改 md"
                "（回车＝Y）："
            )
        except (EOFError, KeyboardInterrupt):
            return "skip"
        value = ans.strip().lower()
        if value in ("", "y", "yes"):
            return "use"
        if value in ("w", "write"):
            return "write"
        if value in ("n", "no"):
            return "skip"
        print("  请回答 Y / w / n。")


def resolve_levels_for_md(path, meta, tree, interact=True):
    """确定这份大纲 md 用哪个层级模式。返回 levels；None
    表示需要用户先改 md。

    顺序：md 里写的 levels → 结构推断。两者冲突或推断不出时，
    交互式交给人选
    （可以代写回 md），命令行则给出明确的改法。
    """
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        text = ""

    def need_fix(msg):
        print(f"  × {msg}")
        print("    请在 md 头部（`---` 之间）补一行，例如：")
        print("        levels: chapter, section, subsection")
        print("    含义：一级目录用 \\chapter、二级用 \\section、三级用 \\subsection。")
        print(
            "    也可写简写名（textbook / textbook-part / two-level / article / grouped），"
        )
        print("    或 `-` 表示某层只作分组。完整清单见 new_note.py 的模块文档。")
        return None

    written = (meta.get("levels") or "").strip()
    cand, why = infer_levels(tree, text)
    depth = tree_depth(tree)

    if written:
        try:
            levels = resolve_levels(written)
        except OutlineError as error:
            if interact:
                return need_fix(f"md 里的 levels 有问题：{error}")
            print(f"× md 里的 levels 有问题：{error}")
            return None
        if len(levels) == depth:
            print(f"  层级模式：{describe_levels(levels)}（写在 md 头部）")
            return levels
        msg = (
            f"md 写了 {len(levels)} 个命令（{', '.join(levels)}），"
            f"但标题有 {depth} 层，两者必须一致"
        )
        if not interact:
            print(f"× {msg}")
            if cand:
                print(f"  按结构应为：{', '.join(cand)}（{why}）")
            print("  请改 md 的 levels 行，或用 --levels 指定。")
            return None
        print(f"  ! {msg}")
        if cand is None:
            return need_fix(f"{msg}；而且{why}")
        print(f"  按结构推断应为：{describe_levels(cand)}")
        print(f"  依据：{why}")
        choice = _ask_levels_choice()
        if choice == "use":
            return cand
        if choice == "write":
            ok, info = set_levels_in_md(path, cand)
            print(f"  {'√' if ok else '×'} {info}")
            return cand if ok else None
        return need_fix("你选择先去改 md")

    # md 里没写 levels
    if cand is None:
        return need_fix(f"md 里没写 levels，而且{why}")
    print("  md 里没写 levels（层级模式）——")
    print(f"    按结构推断为：{describe_levels(cand)}")
    print(f"    依据：{why}")
    if not interact:
        print(f"    （想固定下来就在 md 头部加一行：levels: {', '.join(cand)}）")
        return cand
    choice = _ask_levels_choice()
    if choice == "use":
        return cand
    if choice == "write":
        ok, info = set_levels_in_md(path, cand)
        print(f"  {'√' if ok else '×'} {info}")
        return cand if ok else None
    return need_fix("你选择先去改 md")


def sh(cmd, cwd=None):
    try:
        result = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_NO_WINDOW,
        )
        return (
            result.returncode == 0,
            (result.stdout or "").strip(),
            (result.stderr or "").strip(),
        )
    except FileNotFoundError:
        # 与 manager.run() / git_setup 一致：命令缺失时给中文提示，
        # 不抛栈
        return False, "", f"未找到命令：{cmd[0]}"


def read_conf(path):
    mapping = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("#") or "=" not in line:
                continue
            k, text = line.split("=", 1)
            mapping[k.strip()] = text.strip()
    return mapping


def notes_root():
    cfg = read_conf(_MANAGER_CONF)
    root = cfg.get("root", "")
    if root:
        path = Path(os.path.expanduser(os.path.expandvars(root)))
        if path.is_dir():
            return path
    guess = WORKSPACE / "Learning/LaTeXNotes"
    return guess if guess.is_dir() else None


# 大纲解析

_HEADING_RE = re.compile(r"^(#{1,6})[ \t]+(.*\S)[ \t]*$")

#: 目录/文件名允许的形态：ASCII 开头，不含 Windows 非法字符与空白、
#: 反斜杠。
#: （允许点与逗号 —— 真实笔记里有 `1_K.u,_C` 这类文件名。）
_DIR_NAME_RE = re.compile(r"^[A-Za-z0-9][^\\/:*?\"<>|\s]*$")

#: 旧「缩进 + |」格式的层级语义，等价于 grouped 预设（中间层只作分组）。
_LEGACY_LEVELS = ["chapter", "-", "section"]


def _parse_front_matter(text):
    """解析 md 头部的 `---` 元信息块，返回（meta，正文）。

    只认 `键: 值` 的单行写法，不引入 YAML 依赖；文件头没有 `---`
    就当成没有元信息。
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            meta = {}
            for ln in lines[1:i]:
                if ln.strip().startswith("#") or ":" not in ln:
                    continue
                k, value = ln.split(":", 1)
                meta[k.strip().lower()] = value.strip().strip("\"'")
            return meta, "\n".join(lines[i + 1 :])
    raise OutlineError("开头的 `---` 没有配对的结束 `---`")


def _make_node(body, where):
    """`目录名 | 中译名` → 节点。中译名可省，省了退用目录名。"""
    name, sep, label = body.partition("|")
    name = re.sub(r"\s+", "_", name.strip())
    label = label.strip() if sep else ""
    if not name:
        raise OutlineError(f"{where}：`|` 左边没写目录名")
    if not _DIR_NAME_RE.match(name):
        raise OutlineError(
            f"{where}：目录名 {name!r} 不合规 —— 只能用英文/数字/下划线/连字符/点/逗号，"
            f"中文请写在 `|` 右边（如 `Terms | 项`）"
        )
    return {"name": name, "label": label, "children": []}


def parse_md_outline(text):
    """解析 Markdown 大纲。返回（树，层级数）。

    `#` 是最外层，逐级往下（不跳级、必须从最浅的一层开始）。
    """
    heads = []
    for line_no, ln in enumerate(text.splitlines(), 1):
        match = _HEADING_RE.match(ln)
        if match:
            heads.append((len(match.group(1)), match.group(2), line_no))
    if not heads:
        raise OutlineError("没有找到任何 Markdown 标题（形如 `# 标题`）")

    base = min(lv for lv, _, _ in heads)
    if heads[0][0] != base:
        raise OutlineError(
            f"第 {heads[0][2]} 行的标题不是最外层 —— " f"大纲应从 `{'#' * base}` 开始写"
        )
    depth = max(lv for lv, _, _ in heads) - base + 1

    root = []
    stack = [(base - 1, root)]  # stack[0][1] 就是根列表（别另建变量，见旧注释）
    for lv, body, line_no in heads:
        while len(stack) > 1 and lv <= stack[-1][0]:
            stack.pop()
        if lv > stack[-1][0] + 1:
            raise OutlineError(
                f"第 {line_no} 行跳级了：`{'#' * lv}` 前面缺 " f"`{'#' * (lv - 1)}`"
            )
        node = _make_node(body, f"第 {line_no} 行")
        stack[-1][1].append(node)
        stack.append((lv, node["children"]))
    return root, depth


def parse_indent_outline(text):
    """旧格式（缩进 + `|`）解析成同样的树。"""
    stack = [(-1, [])]
    for line_no, raw in enumerate(text.splitlines(), 1):
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        node = _make_node(raw.strip(), f"第 {line_no} 行")
        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()
        stack[-1][1].append(node)
        stack.append((indent, node["children"]))
    return stack[0][1]


def _parse_direct(spec):
    """`direct: 1, 3` → {1, 3}。章号从 1 起，不计附录。"""
    return {
        int(part) for part in re.split(r"[,，;；\s]+", spec or "") if part.isdigit()
    }


def _apply_direct(tree, nums):
    """标出「目直挂」的节点，并处理书级附录。

    两种情形，标记后 `_build_content` 不再建中间目录，`content_files`
    的预览与
    `materials.entries_from_outline` 的编号（`C##/N##`、`A##/N##`）
    三处口径一致：

    - `direct: 1, 3` 列出的章：书上这几章没有 §，目直接挂章；
    - 顶层附录节点：规范里书级附录就是 `Materials/A##/N##` 平铺，
      目直接挂附录。
    """
    item, seen = 0, set()
    for node in tree:
        if materials.is_appendix(node["name"]):
            if node["children"] and not any(k["children"] for k in node["children"]):
                node["direct"] = True
            continue
        item += 1
        if item not in nums:
            continue
        seen.add(item)
        node["direct"] = True
        for child in node["children"]:
            if child["children"]:
                raise OutlineError(
                    f"第 {item} 章（{node['name']}）标为章直挂目，但目 {child['name']} 下面还有一层；"
                    f"章直挂目时目下不能再分节"
                )
    missing = nums - seen
    if missing:
        raise OutlineError(
            "direct 指向不存在的章号：" + "、".join(str(x) for x in sorted(missing))
        )


def read_outline_file(path):
    """读大纲文件并解析。返回（meta，树，层级命令列表 或 None）。

    Markdown 标题式与旧的缩进式都认：文件里有 `# 标题` 就是前者。
    md 里写了 levels 就直接解析出来返回（
    **层数是否与结构相符留给调用方判定** ——
    那里能给出「按结构应为 X」的建议，比在这里硬报错有用）；没写则返回
    None。
    头部写了 `direct:` 时顺手把章直挂目标到大纲节点上。
    """
    text = Path(path).read_text(encoding="utf-8")
    meta, body = _parse_front_matter(text)
    if any(_HEADING_RE.match(ln) for ln in text.splitlines()):
        tree, _depth = parse_md_outline(body)
        _apply_direct(tree, _parse_direct(meta.get("direct")))
        spec = meta.get("levels", "")
        return meta, tree, (resolve_levels(spec) if spec else None)

    tree = parse_indent_outline(body)
    _apply_direct(tree, set())
    return meta, tree, list(_LEGACY_LEVELS)


def _numbered_name(node, index):
    """目录/文件名补编号：显式 `3_xxx` 照用、附录不补号、
    其余按层内序号补。

    实现在 `materials.py`（资料编号要跟 TeX 目录名对齐，
    两边不能各写一份）。
    """
    return materials.numbered_name(node, index)


_LATEX_ESCAPE = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}


def _latex_escape(text):
    """把纯文本转义成可安全放进标题命令的形式（`_`、`&`、`%` 等）。"""
    return "".join(_LATEX_ESCAPE.get(ch, ch) for ch in text)


def _title_cmd(level, label):
    """该层的标题命令；`-`（分组层）或标题为空时返回 None。"""
    if level == "-" or not label:
        return None
    return f"\\{level}{{{_latex_escape(label)}}}"


def content_files(tree, levels, with_intro=False, with_summary=False):
    """列出结构将产生的文件（预览用）。"""
    out, depth = [], len(levels)

    def walk(node, prefix, i, index):
        name = _numbered_name(node, index)
        here = f"{prefix}/{name}" if prefix else name
        if i == depth - 1:
            mark = f"   \\{levels[i]}" if levels[i] != "-" else "   （无标题）"
            out.append(f"Content/{here}.tex{mark}")
            return
        if with_intro and i == 0 and levels[i] != "-":
            out.append(
                f"Content/{here}/{_INTRO_FILE}   （{_level_prefix(levels[i])}导引）"
            )
        out.append(f"Content/{here}/index.tex")
        direct = node.get("direct") and i < depth - 1
        for k, child in enumerate(node["children"], 1):
            if direct:  # 章直挂目：子节点就是目级 .tex
                cmd = levels[depth - 1]
                mark = f"   \\{cmd}" if cmd != "-" else "   （无标题）"
                out.append(f"Content/{here}/{_numbered_name(child, k)}.tex{mark}")
            else:
                walk(child, here, i + 1, k)
        if with_summary and levels[i] != "-":
            out.append(
                f"Content/{here}/{_SUMMARY_DIR}/index.tex   （{_level_prefix(levels[i])}小结）"
            )
            out.append(f"Content/{here}/{_SUMMARY_DIR}/intro.tex")
            out.append(f"Content/{here}/{_SUMMARY_DIR}/{_SUMMARY_ENTRY}")

    for j, chap in enumerate(tree, 1):
        walk(chap, "", 0, j)
    return out


def _top_chapters(tree, levels):
    """main.tex 里每一组的 (\\input 路径, 中译名)。

    逐层目录时输入各自目录的 index；只有一层时，
    顶层节点本身就是叶子文件。
    """
    single = len(levels) == 1
    out = []
    for j, node in enumerate(tree, 1):
        name = _numbered_name(node, j)
        path = f"./Content/{name}" if single else f"./Content/{name}/index"
        out.append((path, node["label"] or name))
    return out


def tree_depth(tree):
    """树的最大层数（顶层算 1 层）。"""
    if not tree:
        return 0
    return 1 + max((tree_depth(item["children"]) for item in tree), default=0)


def _build_content(content_dir, tree, levels, with_intro=False, with_summary=False):
    """按树与层级命令生成章节目录、index.tex 与叶子文件。

    标题命令的落点：层1 的进 main.tex（见 _rewrite_main_tex）；层2
    及更深层的
    标题只在**该子树的第一个文件**里出现一次 —— 所以 `pending`
    是所有兄弟共用
    的一个列表，被第一个叶子取走后清空。若某层节点下面没有更细的标题，
    它自己的标题就落在它自己的 index.tex 里（占位，便于先建骨架）。

    `with_intro` 给最外层建导引、`with_summary`
    给所有会产生目录的层建小结，
    并把对应的 `\\input` 插进该层的 index.tex（导引在前、小结在最后一条
    `\\input`
    之后，与模板 Math-Note 的既有写法一致）。
    """
    depth = len(levels)

    def emit_leaf(node, prefix, index, pending, cmd):
        """写一个目级 `.tex`，返回该文件的 `\\input` 行。"""
        name = _numbered_name(node, index)
        title = _title_cmd(cmd, node["label"] or name)
        body = pending + ([title] if title else [])
        pending.clear()
        _write_text_file(
            content_dir / f"{prefix}/{name}.tex",
            ("\n".join(body) + "\n\n") if body else "",
        )
        return f"\\input{{./Content/{prefix}/{name}}}"

    def emit(node, prefix, i, index, pending):
        name = _numbered_name(node, index)
        label = node["label"] or name
        here = f"{prefix}/{name}" if prefix else name
        title = _title_cmd(levels[i], label)

        if i == depth - 1:  # 叶子：一个 .tex
            return emit_leaf(node, prefix, index, pending, levels[i])

        cur = content_dir / here  # 目录
        cur.mkdir(parents=True, exist_ok=True)
        if title and i > 0:
            pending.append(title)
        if node.get("direct") and i < depth - 1:
            # 章直挂目：该章的子节点就是目级文件，中间不建节目录
            leaf_cmd = levels[depth - 1]
            inputs = [
                emit_leaf(child, here, k, pending, leaf_cmd)
                for k, child in enumerate(node["children"], 1)
            ]
        else:
            inputs = [
                emit(child, here, i + 1, k, pending)
                for k, child in enumerate(node["children"], 1)
            ]

        head, tail = [], []
        if with_intro and i == 0 and levels[i] != "-":
            _write_text_file(
                content_dir / f"{here}/{_INTRO_FILE}", _intro_text(levels[i], i)
            )
            head.append(_intro_input(here))
        if with_summary and levels[i] != "-":
            for rel_path, text in _summary_files(here, levels[i]):
                _write_text_file(content_dir / rel_path, text)
            tail.append(_summary_input(here))

        if inputs:
            body = head + inputs + tail
        elif pending:  # 空节点：就地落标题
            body = pending + head + tail
            pending.clear()
        else:
            body = head + tail
        (cur / "index.tex").write_text(
            ("\n".join(body) + "\n") if body else "", encoding="utf-8", newline=""
        )
        return f"\\input{{./Content/{here}/index}}"

    for j, chap in enumerate(tree, 1):
        emit(chap, "", 0, j, [])


def _rewrite_main_tex(main_tex, name, chapters, top_cmd=None, clear_author=False):
    r"""更新 main.tex：标题，以及正文主体（`\mainmatter` …
    `\backmatter`）的章节骨架。

    `chapters` 是 [(层1目录名, 层1中译名), ...]，`top_cmd`
    是最外层的标题命令
    （`-` 表示该层不产生标题）。有大纲时正文主体被重写成「标题命令 +
    `\input`」的
    成对分组，逐行对应现有笔记的 main.tex；
    **没有大纲时正文主体原样不动**，
    只把模板里那行 `\part{测试部分}` 改名成笔记名。
    """
    if not main_tex.is_file():
        return False
    # 保留原换行：text 模式读入会把 CRLF 变成 LF，写回就整文件改了行尾
    raw_text = main_tex.read_text(encoding="utf-8", newline="")
    eol = "\r\n" if "\r\n" in raw_text else "\n"
    text = raw_text.replace("\r\n", "\n")
    # 标题里含 \textbf{}，必须贪婪匹配到行尾最后一个 }；
    # 用 lambda 作替换，避免 re 把转义反斜杠当组引用
    safe_name = _latex_escape(name)
    metadata_ref = re.search(
        r"(?m)^[ \t]*\\input\{(?:\./)?config/metadata(?:\.tex)?\}", text
    )
    metadata = main_tex.parent / "config" / "metadata.tex"
    title_text = (
        metadata.read_text(encoding="utf-8", newline="") if metadata_ref else text
    )
    title_rewritten, title_hits = re.subn(
        r"\\title\{[^\r\n]*\}",
        lambda record: "\\title{\\Huge\\textbf{" + safe_name + "}}",
        title_text,
        count=1,
    )
    if not title_hits:
        print(r"  ! 配置中未找到 \title{...}，标题未改写")
    if clear_author:
        title_rewritten = re.sub(
            r"(?m)^([ \t]*)\\author\{[^\r\n]*\}([ \t]*)$",
            lambda record: record[1] + r"\author{}" + record[2],
            title_rewritten,
        )
    if metadata_ref and title_rewritten != title_text:
        metadata.write_text(title_rewritten, encoding="utf-8", newline="")
    new = text if metadata_ref else title_rewritten
    if "\\part{测试部分}" not in new and not clear_author:
        print("  ! main.tex 中未找到 \\part{测试部分}，部分标题未改写")
    new = new.replace("\\part{测试部分}", "\\part{" + safe_name + "}")

    match = re.search(r"(\\mainmatter[ \t]*\n)(.*?)(\s*\\backmatter)", new, flags=re.S)
    if match and chapters:
        groups = []
        for path, label in chapters:
            block = []
            if top_cmd and top_cmd != "-":
                block.append(f"\\{top_cmd}{{{label}}}")
            block.append(f"\\input{{{path}}}")
            groups.append("\n\n".join(block))
        # 首行补一个空行；尾部的空行由末组（含 \backmatter）自带
        new = (
            new[: match.start()]
            + match.group(1)
            + "\n"
            + "\n\n".join(groups)
            + match.group(3)
            + new[match.end() :]
        )
    elif chapters:
        print("  ! main.tex 中未找到 \\mainmatter … \\backmatter 区间，正文主体未改写")

    if eol != "\n":
        new = new.replace("\n", eol)
    if new == raw_text:
        return True
    main_tex.write_text(new, encoding="utf-8", newline="")
    return True


# 资料归档


def _material_entries(tree, levels):
    """大纲 → 资料目清单（编号规则在 materials.py：C##/S##/N##、
    C##/N##、A##）。
    """
    try:
        return materials.entries_from_outline(tree, levels)
    except materials.MaterialsError as error:
        raise OutlineError(str(error))


def catalog_script():
    """`<缩写>_Content.md` 的唯一生成器（
    `.workbuddy/tools/book/content_catalog.py`）。

    放在 `.workbuddy/` 不在 `WorkingTools/`：它是项目私有工具，
    `WorkingTools/` 要能单独发布。
    新书需要此工具；旧工作区仍可使用原路径。
    """
    tools = WORKSPACE / ".workbuddy" / "tools"
    current = tools / "book" / "content_catalog.py"
    legacy = tools / "content_catalog.py"
    return current if current.is_file() or not legacy.is_file() else legacy


def _run_catalog(target, abbreviation, dry=False):
    """按台账重生成 `<缩写>_Content.md`。返回（ok，说明）。"""
    script = catalog_script()
    cmd = [
        sys.executable,
        "-X",
        "utf8",
        str(script),
        "--root",
        str(target.parent),
        "--book",
        target.name,
        "--abbr",
        abbreviation,
        "--title",
        target.name,
        "--write",
    ]
    hint = subprocess.list2cmdline(["python", *cmd[1:]])
    if not script.is_file():
        return False, f"未找到 {script}；恢复该脚本后可运行：{hint}"
    if dry:
        return True, f"将运行 content_catalog.py 生成 {abbreviation}_Content.md"
    ok, out, err = sh(cmd)
    if not ok:
        return False, f"content_catalog.py 失败：{err or out}"
    if not (target / f"{abbreviation}_Content.md").is_file():
        return False, f"生成器未写出 {abbreviation}_Content.md"
    last = (out.strip().splitlines() or [""])[-1]
    return True, last or "已生成"


def _build_materials(target, abbreviation, entries, dry=False):
    """建 `Materials/` 骨架与 md（只补缺失），再生成
    `<缩写>_Content.md`。
    """
    source = target / "Source.md"
    smap = {}
    if source.is_file():
        smap = materials.read_source_map(source.read_text(encoding="utf-8"))
    created, _skipped = materials.build(
        target / "Materials", entries, abbreviation, smap, dry=dry
    )
    if not entries and not dry:
        (target / "Materials").mkdir(exist_ok=True)
        (target / "Materials" / ".gitkeep").touch(exist_ok=True)
    for rel in created:
        print(f"    ＋ Materials/{rel}")
    ok, msg = _run_catalog(target, abbreviation, dry)
    print(f"  {'√' if ok else '!'} {msg}")
    return ok


# 导引与小结

#: 各级命令对应的中文前缀，用来拼「本章导引」「本节小结」这类标题。
_LEVEL_PREFIX = {
    "part": "本部分",
    "chapter": "本章",
    "section": "本节",
    "subsection": "本小节",
    "subsubsection": "本目",
    "paragraph": "本段",
    "subparagraph": "本小段",
}

_INTRO_FILE = "intro.tex"  #: 层内导引的文件名
_SUMMARY_DIR = "Summary"  #: 小结目录名
_SUMMARY_ENTRY = "01_summary.tex"  #: 小结条目的默认文件名

#: `Content/` 下与正文脉络无关的目录：扫描已有笔记时一律跳过。
_IGNORE_DIRS = {"Summary", "Exercise", "Materials", "Figures", "Preface", "Appendix"}

_INTRO_HINT = {
    0: "交代本章要解决的问题、与前后章的关系、以及阅读顺序建议",
    1: "交代本节要解决的问题、与前后节的衔接",
}
_DEFAULT_INTRO_HINT = "交代这一层要解决的问题、与相邻部分的关系、以及阅读顺序建议"
_SUMMARY_HINT = "汇总本层的主要结论与引入的记号，便于回查"


def _level_prefix(cmd):
    """章节命令 → 中文层名前缀（chapter → 本章）。"""
    return _LEVEL_PREFIX.get(cmd, f"本{cmd}")


def _next_cmd(cmd, offset=1):
    """命令的下一（下二…）级；越出 LaTeX 层级上限时退回最末一级。"""
    i = min(SECTION_CMDS.index(cmd) + offset, len(SECTION_CMDS) - 1)
    return SECTION_CMDS[i]


def _summary_cmds(cmd):
    r"""小结用的三个命令：(小结标题, 小结内导引, 小结内条目)。

    模板的写法是：小结本身占**下一级**编号标题（章的小结是
    `\section{本章小结}`），
    而小结内部的导引与条目再降一级、用带 `*` 与不带 `*` 区分 ——
    节的小结因此用到
    `\subsubsection`，与正文只到 `\subsection` 并不冲突。
    """
    return _next_cmd(cmd, 1), _next_cmd(cmd, 2), _next_cmd(cmd, 2)


def _is_ignored_dir(name):
    """`Content/` 下的目录是否与正文脉络无关（小结、习题、附录、图表、
    隐藏目录）。
    """
    return (
        name in _IGNORE_DIRS
        or name.startswith("Appendix")
        or name.startswith("_")
        or name.startswith(".")
    )


def _write_text_file(path, text):
    """建父目录并写文件（LF）；写不成时抛 OSError 交给调用方。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="")


def _intro_text(cmd, layer=0):
    """层内导引的文件内容：无编号标题 ＋ 手工进目录 ＋ 一行写作提示。"""
    sub = _next_cmd(cmd, 1)
    title = _level_prefix(cmd) + "导引"
    return (
        f"\\{sub}*{{{title}}}\n"
        f"\\phantomsection\n"
        f"\\addcontentsline{{toc}}{{{sub}}}{{{title}}}\n\n"
        f"% {title}：{_INTRO_HINT.get(layer, _DEFAULT_INTRO_HINT)}。\n"
    )


def _intro_input(rel):
    """层内导引的 `\\input` 行；rel
    是该层目录在 Content 下的相对路径。
    """
    return f"\\input{{./Content/{rel}/intro}}"


def _summary_input(rel):
    """小结的 `\\input` 行。"""
    return f"\\input{{./Content/{rel}/{_SUMMARY_DIR}/index}}"


def _summary_files(rel, cmd):
    """小结三件套：[(相对 Content 的路径, 内容), …]。rel
    为该层目录的相对路径。
    """
    head, sub, entry = _summary_cmds(cmd)
    pre = _level_prefix(cmd)
    stem = _SUMMARY_ENTRY[:-4]  # 去掉 .tex
    return [
        (
            f"{rel}/{_SUMMARY_DIR}/index.tex",
            f"\\{head}{{{pre}小结}}\n\n"
            f"\\input{{./Content/{rel}/{_SUMMARY_DIR}/intro}}\n"
            f"\\input{{./Content/{rel}/{_SUMMARY_DIR}/{stem}}}\n",
        ),
        (
            f"{rel}/{_SUMMARY_DIR}/intro.tex",
            f"\\{sub}*{{导引}}\n"
            f"\\phantomsection\n"
            f"\\addcontentsline{{toc}}{{{sub}}}{{导引}}\n\n"
            f"% 交代小结的取舍与范围。\n",
        ),
        (
            f"{rel}/{_SUMMARY_DIR}/{_SUMMARY_ENTRY}",
            f"\\{entry}{{小结内容}}\n\n% {_SUMMARY_HINT}。\n",
        ),
    ]


# 已有笔记：扫描结构并补上


def _scan_content(content_dir):
    """读 `Content/` 的目录层级。返回 (layers, depth)。

    `layers[i]` 是第 i+1 层的目录（i=0 即章目录），`depth` 是正文层数。
    末层有两种落点：目录下面还有普通 `.tex` 时，那些文件就是末层；
    目录里只有
    `index.tex`（正文直接写在里面）时，它自己充当末层 ——
    所以不能只看有没有
    普通 `.tex`，否则「节即叶子」的笔记会被判成 0 层。
    """
    layers, depth = {}, 0

    def walk(path, i):
        nonlocal depth
        has_plain_tex = False
        for child in sorted(path.iterdir()):
            if child.is_dir():
                if _is_ignored_dir(child.name):
                    continue
                layers.setdefault(i, []).append(child)
                walk(child, i + 1)
            elif child.suffix == ".tex" and child.name != "index.tex":
                has_plain_tex = True
                depth = max(depth, i + 1)
        if not has_plain_tex and i >= 1:  # 只有 index.tex：它就是落点
            depth = max(depth, i)

    walk(content_dir, 0)
    return layers, depth


def _guess_levels_for_note(target, depth):
    """就地从笔记文件推层级命令。返回（levels 或 None，依据）。

    先看 `main.tex` 与正文里**实际出现过**的命令（被 `%`
    注释掉的章也算，它仍占一层）；
    数目对不上层数时，按层数套惯例起点。**不从目录名或标题文字猜**。
    """
    chunks = []
    main = target / "main.tex"
    if main.is_file():
        try:
            chunks.append(main.read_text(encoding="utf-8"))
        except OSError:
            pass
    content = target / "Content"
    for path in sorted(content.rglob("*.tex")) if content.is_dir() else []:
        if any(_is_ignored_dir(part) for part in path.relative_to(content).parts[:-1]):
            continue
        try:
            chunks.append(path.read_text(encoding="utf-8"))
        except OSError:
            pass

    mentioned = _levels_mentioned("\n".join(chunks))
    if len(mentioned) == depth:
        return mentioned, f"正文与 main.tex 里出现过的命令正好是这 {depth} 个"

    start = _LEVEL_START_BY_DEPTH.get(depth, 0)
    levels = SECTION_CMDS[start : start + depth]
    if len(levels) == depth:
        return levels, f"按结构（{depth} 层）推断"
    return None, f"正文有 {depth} 层，凑不出合法的层级命令序列"


def _insert_input_line(text, line, before_appendix):
    """把一行 `\\input` 插进 index.tex 文本。返回 (新文本, 是否改动)。

    已存在同一行时原样返回。`before_appendix=False`（导引）插在**第一条
    `\\input`
    之前**——开头的注释行留在最上面；`True`（小结）插在**第一条指向附录的
    `\\input`
    之前**，没有附录则接在最后一条 `\\input` 之后。

    末尾有没有换行**按原样保留**：只往里插行，
    不顺手改文件末行的结构（改了他人的
    文件，diff 里就会多出一对莫名其妙的「删末行 ＋ 加末行」）。
    """
    if re.search(r"^\s*" + re.escape(line.strip()) + r"\s*(?:%.*)?$", text, re.M):
        return text, False
    trailing = text == "" or text.endswith("\n")
    lines = text.splitlines()
    inputs = [i for i, ln in enumerate(lines) if re.match(r"\s*\\input\{", ln)]
    if before_appendix:
        pos = next((i for i in inputs if "Appendix" in lines[i]), None)
        if pos is None:
            pos = inputs[-1] + 1 if inputs else len(lines)
    else:
        pos = inputs[0] if inputs else len(lines)
    lines.insert(pos, line)
    return "\n".join(lines) + ("\n" if trailing else ""), True


def add_intro_summary(
    target, levels=None, do_intro=True, do_summary=True, dry=False, log=print
):
    """对**已有笔记**补导引与小结：建文件 ＋ 在各级 index.tex 里插
    `\\input`。

    - 导引只加在最外层（章 / 节）；小结加在所有**会产生目录**的层（末层
      是 .tex，不加）。
    - 已存在的文件与已存在的 `\\input` 行都不动，所以可以反复跑。
    - `dry=True` 只统计，不落盘。

    返回 (levels, depth, created, touched, skipped)；日志按行打印。
    """
    content = target / "Content"
    if not content.is_dir():
        raise OutlineError(f"{target.name} 下没有 Content/ 目录")
    layers, depth = _scan_content(content)
    if not depth:
        raise OutlineError(f"{target.name}/Content 下没找到正文 .tex 文件")

    why = ""
    if not levels:
        levels, why = _guess_levels_for_note(target, depth)
        if not levels:
            raise OutlineError(why)
    elif len(levels) != depth:
        raise OutlineError(
            f"层级模式给了 {len(levels)} 个命令（{', '.join(levels)}），"
            f"但正文有 {depth} 层，两者必须一致"
        )
    log(f"  层级模式：{describe_levels(levels)}" + (f"（{why}）" if why else ""))

    created, touched, skipped = [], [], []

    def ensure(rel_path, text):
        path = content / rel_path
        if path.exists():
            skipped.append(rel_path)
            return
        if not dry:
            _write_text_file(path, text)
        created.append(rel_path)

    def touch(index_path, line, before_appendix):
        if not index_path.is_file():
            if not dry:
                _write_text_file(index_path, line + "\n")
            touched.append(f"{index_path.relative_to(target).as_posix()}（新建）")
            return
        old = index_path.read_text(encoding="utf-8")
        new, changed = _insert_input_line(old, line, before_appendix)
        if not changed:
            skipped.append(index_path.relative_to(target).as_posix())
            return
        if not dry:
            index_path.write_text(new, encoding="utf-8", newline="")
        touched.append(index_path.relative_to(target).as_posix())

    # 层 0：导引
    if do_intro and levels[0] != "-":
        for path in layers.get(0, []):
            rel = path.relative_to(content).as_posix()
            ensure(f"{rel}/{_INTRO_FILE}", _intro_text(levels[0], 0))
            touch(path / "index.tex", _intro_input(rel), before_appendix=False)

    # 小结：所有会产生目录的层
    if do_summary:
        for i in range(depth - 1):
            cmd = levels[i] if i < len(levels) else None
            if not cmd or cmd == "-":
                continue
            for path in layers.get(i, []):
                rel = path.relative_to(content).as_posix()
                for rel_path, text in _summary_files(rel, cmd):
                    ensure(rel_path, text)
                touch(path / "index.tex", _summary_input(rel), before_appendix=True)

    log(
        f"  {'将新建' if dry else '已新建'} {len(created)} 个文件，"
        f"{'将改动' if dry else '已改动'} {len(touched)} 个 index.tex，"
        f"跳过已存在 {len(skipped)} 处"
    )
    for record in created:
        log(f"    ＋ {record}")
    for record in touched:
        log(f"    ~ {record}")
    if skipped:
        shown = skipped[:6]
        log("    = " + "、".join(shown) + ("…" if len(skipped) > len(shown) else ""))
    return levels, depth, created, touched, skipped


# 复制

_TEST_DIR = re.compile(r"(^|[_\-\s])Test([_\-\s]|$)")


def _copy_item(src, dst, dry, skip_test_dirs=False):
    if src.is_file():
        if (
            src.suffix.lower() in _SKIP_SUFFIX
            or src.name.endswith(".synctex.gz")
            or src.name in _SKIP_NAMES
        ):
            return
        if not dry:
            shutil.copy2(src, dst)
        return
    if skip_test_dirs and _TEST_DIR.search(src.name):
        return
    if not dry:
        dst.mkdir(parents=True, exist_ok=True)
    for child in sorted(src.iterdir()):
        if child.name in _SKIP_NAMES:
            continue
        _copy_item(child, dst / child.name, dry, skip_test_dirs)


def install_hook(target, dry):
    """把提交前扫描钩子装进新仓库的 `.git/hooks/`。

    钩子本身是纯 sh 脚本，沿仓库祖先目录查找项目扫描入口，
    不含任何本机路径，所以可以直接复制过去。

    返回（ok，说明）。安装失败时停止首次提交和远端发布。
    """
    if not HOOK_SRC.is_file():
        return False, "未找到钩子源文件。"
    if dry:
        return True, ".git/hooks/pre-commit（提交前本机信息扫描）"
    try:
        dst = target.resolve() / ".git" / "hooks" / "pre-commit"
        ok, configured, _ = sh(
            [
                "git",
                "rev-parse",
                "--path-format=absolute",
                "--git-path",
                "hooks/pre-commit",
            ],
            cwd=str(target),
        )
        actual = Path(configured)
        if not ok or not actual.is_absolute():
            return False, "无法核对 Git 生效的钩子路径。"
        if actual.resolve() != dst or dst.resolve() != dst:
            return (
                False,
                "Git 生效的钩子路径不是新仓库默认路径，请核对 core.hooksPath。",
            )
        dst.parent.mkdir(parents=True, exist_ok=True)
        template = HOOK_SRC.read_bytes()
        try:
            with dst.open("xb") as hook:
                hook.write(template)
        except FileExistsError:
            if dst.is_symlink() or not dst.is_file() or dst.read_bytes() != template:
                return False, "已有 pre-commit 与当前模板不同，已保留。"
        os.chmod(dst, 0o755)  # Windows 上近乎空操作，POSIX 上必需
    except (OSError, RuntimeError):
        return False, "无法读取、写入或启用新仓库的 pre-commit。"
    return True, ".git/hooks/pre-commit（提交前本机信息扫描）"


def _strip_test_sections(root, dry):
    """删除模板的测试目录与对应 \\input。

    目录名按「Test 作为独立段」匹配（`01_Test_Chapter`、
    `Appendix_Test_A`），
    避免把 `Testing_Notes`、`Contest_Problems` 这类名字误删。
    """
    removed = []
    for path in sorted(root.rglob("*"), key=lambda x: -len(x.parts)):
        if path.is_dir() and _TEST_DIR.search(path.name):
            removed.append(path)
            if not dry:
                try:
                    shutil.rmtree(path)
                except OSError as error:
                    print(f"  ! 清理测试目录 {path.name} 失败：{error}")
    if dry:
        return [str(path.relative_to(root)) for path in removed]
    for tex in root.rglob("*.tex"):
        try:
            # 保留原换行风格：text 模式会把 CRLF 读成 LF，
            # 写回时整文件被改成 LF
            text = tex.read_text(encoding="utf-8", newline="")
        except OSError:
            continue
        eol = "\r\n" if "\r\n" in text else "\n"

        def drop(match):
            return "" if _TEST_DIR.search(match.group(1)) else match.group(0)

        # 一行里可能并列多个 \input，逐行只处理首个会漏删
        new = re.sub(r"\\input\{([^{}]+)\}", drop, text)
        new = re.sub(r"(?:[ \t]*\r?\n){3,}", eol + eol, new)
        if new != text:
            tex.write_text(new, encoding="utf-8", newline="")
    return [str(path.relative_to(root)) for path in removed]


def _book_source(text, abbreviation):
    """保留来源骨架，更新绑定标识并去掉模板专用入口。"""
    if re.search(r"^项目资料标识[：:].*$", text, re.M):
        text = re.sub(
            r"^项目资料标识[：:].*$",
            f"项目资料标识：{abbreviation}",
            text,
            count=1,
            flags=re.M,
        )
    else:
        title, sep, body = text.partition("\n")
        text = (
            f"{title}\n\n项目资料标识：{abbreviation}\n" + body
            if sep
            else (f"# 资料与来源\n\n项目资料标识：{abbreviation}\n\n{text}\n")
        )
    text = text.replace(
        "- 缩写：BOOK（占位，须按所选版本前言核定）",
        f"- 缩写：{abbreviation}（待核原书简称证据）",
    )
    text = text.replace(
        "将 `BOOK` 换成该笔记的项目资料标识，并另行记录原书简称的证据。",
        "原书简称及其核定依据写在本表下方。",
    )
    text = text.replace(
        "按[资料维护指南](docs/materials.md#核对来源与页码)记录", "在依据栏记录"
    )
    return text.replace("模板示例尚未登记底本。", "本书尚未登记底本。")


def _write_book_documents(name, target, template, abbreviation):
    """初始化独立的书稿文档，避免沿用模板演示与修改历史。"""
    from datetime import date

    def write(filename, text):
        (target / filename).write_text(text, encoding="utf-8", newline="")

    catalog = f"{abbreviation}_Content.md"
    build = (
        "在根目录运行 `python -X utf8 build.py note`。脚本将隔离构建并运行 XeLaTeX；"
        "终端列出输出目录。"
        if (target / "build.py").is_file()
        else "在根目录运行两遍 XeLaTeX 编译 `main.tex`，将产物写入工作区的 `tmp/build`。"
    )
    commit = (
        "提交前检查差异并完成编译。用法见 [commit.md](commit.md)。\n"
        if (target / "commit.md").is_file()
        else "提交前检查差异并完成编译。\n"
    )
    docs = [
        ("资料与来源", "Source.md"),
        ("术语", "GLOSSARY.md"),
        ("原书目录", "TOC.md"),
        ("正文与资料绑定", catalog),
        ("台账", "Materials/"),
        ("变更记录", "CHANGELOG.md"),
    ]
    for label, filename in (("提交工具", "commit.md"), ("习题编排", "setup_mode.md")):
        if (target / filename).is_file():
            docs.append((label, filename))
    exercises = (
        "- 自动生成的章标题写在 `main.tex`。另行整理为章入口持有标题后，按"
        " [setup_mode.md](setup_mode.md) 的适用结构检查，再预览习题切换。\n"
        if (target / "setup_mode.md").is_file()
        else ""
    )
    rows = "".join(
        f"| {label} | [{filename}]({filename}) |\n" for label, filename in docs
    )
    write(
        "README.md",
        f"""# {name}

中文数学笔记。本项目的底本、整理范围与核定进度见 [Source.md](Source.md)。

## 简介

本仓库保存书稿、与原书对应的整理资料和术语表。开始写作前登记底本、版次、语言及计划覆盖范围。

## 构建与提交

{build} 手工构建时运行两遍 XeLaTeX，检查主日志没有以 `!` 开头的错误，并确认 PDF 已生成。
工作区的 `build_single` 工具可按章检查已接入的正文。

{commit}
## 项目结构

- `main.tex` 是书稿入口。`Content/` 随大纲或正文建立。
- `preamble/` 管导言与样式。工程专用设置放在随书稿保留的配置中。
- `Materials/` 保存来源定位、整理草稿与审核台账。
- 章节规划见 [{catalog}]({catalog})，原书层级与印刷页码见 [TOC.md](TOC.md)。

## 文档

| 用途 | 入口 |
| --- | --- |
{rows}
## 说明与限制

- 分册、语言与来源政策以 [Source.md](Source.md) 为准，逐目定位登记在 `Materials/` 的 `record.md`。
- 术语以 [GLOSSARY.md](GLOSSARY.md) 中人工确认的条目为准，其他状态不参与注入。
- [{catalog}]({catalog}) 由台账生成，只表示本地安排与文件绑定。来源与内容是否核定须查对应的记录。
{exercises}- 创建远端前核对正文与资料的公开权限。新建工具的 `--push` 会创建公开仓库。

## 变更记录

见 [CHANGELOG.md](CHANGELOG.md)。
""",
    )
    write(
        "TOC.md",
        """# 原书目录

原书目录待录入。选定底本后按 [Source.md](Source.md) 的分册顺序核对，保留目录标题与印刷页码。
""",
    )
    log = template / "CHANGELOG.md"
    dated = (
        re.search(r"^## \[(\d{4}-\d{2}-\d{2})\]", log.read_text(encoding="utf-8"), re.M)
        if log.is_file()
        else None
    )
    provenance = f"- 从 `{template.name}` 初始化书稿与项目文档。"
    if dated:
        provenance += f" 初始化时模板变更日志中的首个日期为 {dated[1]}。"
    write(
        "CHANGELOG.md",
        f"""# {name} · 更新日志

本文件记录本书的变更。日期小节遵循 Keep a Changelog，提交信息遵循 Conventional Commits。

## [{date.today().isoformat()}]

### 新增

{provenance}
""",
    )
    guide = target / "setup_mode.md"
    if guide.is_file():
        text = guide.read_text(encoding="utf-8")
        if "\n## 适用结构\n" in text:
            text = text.replace(
                "\n## 适用结构\n",
                "\n## 适用结构\n\n"
                "本书若由 `new_note.py` 按章大纲生成，章标题在 `main.tex`，不能直接切换。"
                "先检查章下有按节接入的静态索引，将每条 `\\chapter` 移到它所辖章的 `index.tex` 文件开头。"
                "复编核对标题和编号，再执行预览。章直挂目与书级附录仍需按下列限制判断。\n",
                1,
            )
        if "tests/test_setup_mode.py" in text and "\n## 验证\n" in text:
            head, _, _old = text.partition("\n## 验证\n")
            text = (
                head + "\n## 验证\n\n"
                "切换后按 README 的构建说明生成对应版本，核对真实题目的接入顺序、资源路径、题号和定位引用。\n"
            )
        write("setup_mode.md", text)


# 交互式引导


def _ask(prompt, default=""):
    hint = f"（回车＝{default}）" if default else ""
    try:
        ans = input(f"  {prompt}{hint}：").strip()
    except (EOFError, KeyboardInterrupt):
        return None
    return ans or default


def _read_outline_paste():
    """旧的手动粘贴入口（缩进 + `|`），语义等同 grouped 预设。"""
    print("  粘贴章节结构，用缩进表示层级，`|` 分隔目录名与中译名：")
    print("      Modules_over_Rings | 环上的模")
    print("        Basic_definitions | 基本定义")
    print("          Modules | 模")
    print("  单独一行 `END` 结束输入（直接回车表示不用结构）。\n")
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
    text = "\n".join(lines)
    return parse_indent_outline(text) if text.strip() else []


def _choose_levels(default_spec=""):
    """手工挑层级模式（只在「手动粘贴大纲」这条路上用）。返回命令列表；
    取消返回 None。
    """
    print()
    _print_level_presets()
    for _ in range(3):
        spec = _ask("\n写哪个层级模式（简写名或命令序列）", default_spec)
        if not spec:
            return None
        try:
            return resolve_levels(spec)
        except OutlineError as error:
            print(f"  × {error}")
    return None


def check_depth(tree, levels):
    """标题层数必须与层级命令个数相同；不符时返回报错文本。"""
    depth = tree_depth(tree)
    if depth != len(levels):
        return (
            f"大纲有 {depth} 层，但层级模式给了 {len(levels)} 个命令"
            f"（{', '.join(levels)}）—— 两者必须相同"
        )
    return None


def _interactive():
    print("=" * 64)
    print("  从模板新建笔记")
    print("=" * 64)
    print()

    meta, tree, levels = {}, [], None
    outline_path = _ask(
        "大纲 md 文件路径（回车＝不生成骨架，输入 paste＝手动粘贴大纲）"
    )
    paste = bool(outline_path) and outline_path.lower() == "paste"

    if outline_path and not paste:
        try:
            meta, tree, levels = read_outline_file(outline_path)
        except OSError as error:
            print(f"  × 读不到大纲文件：{error}")
            return 1
        except OutlineError as error:
            print(f"  × 大纲有问题：{error}")
            return 1
        if tree:
            # md 里没写 levels、或写的与结构不符 → 推断 + 让用户定
            if not levels or len(levels) != tree_depth(tree):
                levels = resolve_levels_for_md(outline_path, meta, tree, interact=True)
                if not levels:
                    return 1
            print(
                f"  已读入 {len(tree)} 个顶层节点，共 "
                f"{len(content_files(tree, levels))} 个文件"
            )
        else:
            print("  ! 大纲里没有任何标题，按「不生成骨架」处理。")
    levels = levels or []

    name = _ask("\n新书目录名（小写字母数字，单词间用连字符）", meta.get("name", ""))
    if not name:
        print("  已取消。")
        return 1

    templates = []
    tdir = WORKSPACE / "Learning/LaTeXTemplate"
    if tdir.is_dir():
        templates = [
            path.name
            for path in sorted(tdir.iterdir())
            if path.is_dir() and (path / "main.tex").is_file()
        ]
    default_tpl = meta.get("template") or (
        "Math-Note" if "Math-Note" in templates else (templates[0] if templates else "")
    )
    if templates:
        print(f"\n  可用模板：{', '.join(templates)}")
    tpl = _ask("模板目录名", default_tpl)
    if not tpl:
        print("  已取消。")
        return 1

    push = (_ask("\n同时建 GitHub 仓库并推送？[y/N]", "N") or "").lower() in (
        "y",
        "yes",
    )

    if paste:
        print()
        tree = _read_outline_paste()
        if tree:
            cand, why = infer_levels(tree)
            if cand:
                print(
                    f"  按结构（{tree_depth(tree)} 层）推断层级为：{describe_levels(cand)}"
                )
                print(f"  依据：{why}")
                try:
                    text = input("  采用？[Y/n]（选 n 就手工挑）：").strip().lower()
                except (EOFError, KeyboardInterrupt):
                    text = "n"
                levels = cand if text in ("", "y", "yes") else _choose_levels()
            else:
                print(f"  ! {why}")
                levels = _choose_levels()
            if not levels:
                print("  已取消。")
                return 1
    levels = levels or []

    if tree:
        bad = check_depth(tree, levels)
        if bad:
            print(f"  × {bad}")
            return 1

    with_intro = with_summary = False
    if tree:
        ans = (
            (
                _ask(
                    "\n骨架里一并建「导引」与「小结」？[y] 都建 / [i] 只建导引"
                    " / [s] 只建小结",
                    "N",
                )
                or ""
            )
            .strip()
            .lower()
        )
        if ans in ("y", "yes", "both", "都建"):
            with_intro = with_summary = True
        elif ans in ("i", "intro", "导引", "引言"):
            with_intro = True
        elif ans in ("s", "summary", "小结"):
            with_summary = True

    root = notes_root()
    if root is None:
        print(
            "  ! 未找到笔记根目录：manager.conf 的 root 无效，"
            "工作区下也没有 Learning/LaTeXNotes。"
        )
        return 1
    target = root / name
    template = tdir / tpl

    print()
    print("-" * 64)
    print(f"  笔记名   ：{name}")
    print(f"  模板     ：{template}")
    print(f"  目标     ：{target}")
    print(f"  远程     ：{'创建并推送' if push else '不创建'}")
    if tree:
        files = content_files(tree, levels, with_intro, with_summary)
        extra = (
            "导引＋小结"
            if with_intro and with_summary
            else "只建导引" if with_intro else "只建小结" if with_summary else "不建"
        )
        print(f"  层级模式 ：{', '.join(levels)}")
        print(f"  导引与小结：{extra}")
        print(f"  章节结构 ：{len(tree)} 个顶层节点 / {len(files)} 个文件")
        for file in files[:12]:
            print(f"             {file}")
        if len(files) > 12:
            print(f"             …（其余 {len(files) - 12} 个）")
    else:
        print(
            "  章节结构 ：不生成（模板自带的示例章会被删除，"
            "\\mainmatter 下留一个空 \\part）"
        )
    print("-" * 64)

    if (_ask("\n  确认执行？[y/N]", "N") or "").lower() not in ("y", "yes"):
        print("  已取消。")
        return 1

    abbreviation = _ask("书籍缩写（按所选版本前言核定）", meta.get("abbreviation", ""))
    return run(
        name,
        template,
        target,
        push,
        tree,
        levels,
        dry=False,
        abbreviation=abbreviation,
        with_intro=with_intro,
        with_summary=with_summary,
    )


# 主流程

#: Windows 保留设备名：以这些名字建目录，系统会静默映射到设备，mkdir
#: 报错或建出「看不见」的目录
_WIN_RESERVED_NAMES = (
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)


def _bad_windows_name(name):
    """Windows 下建目录会出问题的名字，返回原因；没问题返回空串。"""
    if name.split(".")[0].upper() in _WIN_RESERVED_NAMES:
        return f"「{name}」是 Windows 保留设备名，不能用作目录名"
    if name != name.rstrip(" ."):
        return f"「{name}」以空格或句点结尾，Windows 会静默裁掉尾部字符"
    return ""


def run(
    name,
    template,
    target,
    do_push,
    tree,
    levels,
    dry,
    abbreviation=None,
    with_intro=False,
    with_summary=False,
):
    levels = levels or []
    if not template.is_dir():
        print(f"× 模板目录不存在：{template}")
        return 1
    if target.exists():
        print(f"× 目标已存在：{target}")
        return 1
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
        print("× 新书目录使用小写 ASCII 字母和数字，单词间用单个连字符")
        return 1
    bad = _bad_windows_name(name)
    if bad:
        print(f"× {bad}")
        return 1
    if tree:
        bad = check_depth(tree, levels)
        if bad:
            print(f"× {bad}")
            return 1

    archive = (template / "Source.md").is_file()
    entries = []
    if archive:
        if not abbreviation or not re.fullmatch(
            r"[A-Za-z][A-Za-z0-9_-]*", abbreviation
        ):
            print(
                "书籍缩写未核定：请用 --abbreviation 或大纲 abbreviation 字段指定 ASCII 缩写"
            )
            return 1
        for filename in ("GLOSSARY.md", "starter.tex"):
            if not (template / filename).is_file():
                print(f"× 资料模式模板缺少初始化文件：{template / filename}")
                return 1
        catalog_ok, message = _run_catalog(target, abbreviation, dry=True)
        if not catalog_ok:
            print(f"× {message}")
            return 1
        if tree:
            try:
                entries = _material_entries(tree, levels)
            except OutlineError as error:
                print(str(error))
                return 1
            tree = [
                dict(node, direct=True) if materials.is_appendix(node["name"]) else node
                for node in tree
            ]

    destination = target
    if not dry:
        if not HOOK_SRC.is_file():
            print("× 提交前检查缺失，尚未创建目标目录。")
            return 1
        for key in ("user.name", "user.email"):
            ok, value, _ = sh(["git", "config", key], cwd=str(target.parent))
            if not ok or not value.strip():
                print(f"× 请先配置 Git {key}，尚未创建目标目录。")
                return 1
        if do_push and not read_conf(_MANAGER_CONF).get("account"):
            print("× 公开建仓需要先在仓库管理中设置账号。")
            return 1
        # 保留最终路径，生成中断时可用于重试。
        build = WORKSPACE / "tmp/build"
        build.mkdir(parents=True, exist_ok=True)
        if target.parent.stat().st_dev != build.stat().st_dev:
            print("× 请将构建目录和笔记根配置在同一卷以完成原子交付。")
            return 1
        staging = Path(tempfile.mkdtemp(prefix="book-", dir=build))
        target = staging / name
        target.mkdir()
        print(f"生成中断时保留检查现场：{target}")

    print("\n复制骨架：")
    if archive:
        _copy_item(template / "starter.tex", target / "main.tex", dry)
        print("  starter.tex → main.tex")
    for item in (_BOOK_FILES if archive else _COPY_FILES):
        if (template / item).is_file():
            _copy_item(template / item, target / item, dry)
            print(f"  {item}")
    for data in (_BOOK_DIRS if archive else _COPY_DIRS):
        if (template / data).is_dir():
            _copy_item(template / data, target / data, dry, skip_test_dirs=archive)
            print(f"  {data}/")

    if not archive:
        print("\n清理模板自带的测试内容：")
        # 预演时目标目录还没建，只能扫模板。
        removed = _strip_test_sections(template if dry else target, dry)
        print(
            "  （无）"
            if not removed
            else "\n".join(
                f"  {'将移除' if dry else '已移除'} {record}" for record in removed
            )
        )

    print("\n调整 main.tex：")
    chapters = _top_chapters(tree, levels) if tree else []
    top_cmd = levels[0] if levels else None
    if dry:
        print(
            f"  标题 → {name}"
            + (
                f"；正文主体写成 {len(chapters)} 组" f"（\\{top_cmd} ＋ \\input）"
                if chapters
                else ""
            )
        )
    elif _rewrite_main_tex(
        target / "main.tex", name, chapters, top_cmd, clear_author=archive
    ):
        print(
            f"  标题 → {name}"
            + (
                f"；正文主体写成 {len(chapters)} 组" f"（\\{top_cmd} ＋ \\input）"
                if chapters
                else ""
            )
        )
    else:
        print("  （未找到 main.tex，跳过）")

    if tree:
        files = content_files(tree, levels, with_intro, with_summary)
        print(f"\n生成章节骨架（层级：{', '.join(levels)}）：")
        if not dry:
            content = target / "Content"
            content.mkdir(parents=True, exist_ok=True)
            _build_content(content, tree, levels, with_intro, with_summary)
        for item in files:
            print(f"  {item}")
    else:
        detail = "正文入口保留为空。" if archive else "保留模板的空正文入口。"
        print(f"\n章节骨架：未提供大纲，不生成。{detail}")

    if dry:
        if archive:
            print(
                "\n初始化本书 README.md、TOC.md、CHANGELOG.md，并绑定 Source.md 的资料标识。"
            )
            print("\n资料骨架（预演，只列不建）：")
            src_text = (template / "Source.md").read_text(encoding="utf-8")
            created, _ = materials.build(
                target / "Materials",
                entries,
                abbreviation,
                materials.read_source_map(src_text),
                dry=True,
                log=print,
            )
            for rel in created[:12]:
                print(f"    ＋ Materials/{rel}")
            if len(created) > 12:
                print(f"    …（其余 {len(created) - 12} 项）")
            print(f"  {_run_catalog(target, abbreviation, dry=True)[1]}")
        print("\n[预演] 未写入任何文件。")
        return 0

    if archive:
        print("\n资料骨架：")
        source = target / "Source.md"
        source.write_text(
            _book_source(source.read_text(encoding="utf-8"), abbreviation),
            encoding="utf-8",
            newline="",
        )
        if not _build_materials(target, abbreviation, entries, dry=False):
            print(f"  × 目录生成失败。已保留 {target}，尚未初始化 Git。")
            return 1
        _write_book_documents(name, target, template, abbreviation)

    print("\ngit init：")
    ok, _, err = sh(["git", "init", "-q", "-b", "master"], cwd=str(target))
    if not ok:
        print(f"  × 失败：{err}")
        return 1
    print("  √ 分支 master")

    # 提交前先确认 git 身份，缺失时提前中止（否则目录已建、提交失败、
    # 重跑又被拦）
    ok_n, name_out, _ = sh(["git", "config", "user.name"], cwd=str(target))
    ok_e, email_out, _ = sh(["git", "config", "user.email"], cwd=str(target))
    if not (ok_n and name_out.strip() and ok_e and email_out.strip()):
        print("  × 未配置 git 提交身份（user.name / user.email）。")
        print("    已保留生成现场，配置后可以重新运行。")
        return 1

    print("\n安装提交前钩子：")
    hook_ok, hook_msg = install_hook(target, dry)
    print(f"  {'√' if hook_ok else '!'} {hook_msg}")
    if not hook_ok:
        print("  提交前保护安装失败，未提交或发布。")
        return 1

    # 钩子装完后才提交 —— 首次提交也要过一遍本机信息扫描
    ok, out, err = sh(["git", "add", "-A"], cwd=str(target))
    if ok:
        ok, out, err = sh(
            ["git", "commit", "-q", "-m", f"初始化笔记：{name}"], cwd=str(target)
        )
    print("  √ 首次提交完成" if ok else f"  × 提交失败：{err or out}")
    if not ok:
        print("  已中止：提交未完成，不再建立远程仓库。")
        return 1

    if destination.exists() or destination.is_symlink():
        print(f"目标已由其他进程创建，生成现场保留在 {target}")
        return 1
    target.rename(destination)
    target = destination
    if do_push:
        status = publish_note(target, name)
        if status:
            return status

    print(f"\n完成：{target}")
    return 0


def publish_note(target, name):
    """只推送核对清单时的提交。"""
    print("\n创建远程仓库：")
    account = read_conf(_MANAGER_CONF).get("account", "")
    if not account:
        print("  × manager.conf 未配置 account，无法拼出远程地址。")
        print("  本地仓库已就绪，可在网页建库后手工 git remote add。")
        return 1
    ok, revision, _ = sh(["git", "rev-parse", "--verify", "HEAD"], cwd=str(target))
    if not ok or not revision:
        print("  无法核实待发布提交，已停止。")
        return 1
    ok, files, _ = sh(
        ["git", "-c", "core.quotePath=false", "ls-tree", "-r", "--name-only", revision],
        cwd=str(target),
    )
    if not ok or not files.strip():
        print("  无法核实待发布文件，已停止。")
        return 1
    print(files)
    repo = f"{account}/{name}"
    if os.environ.get("TOOLBOX_CONFIRM") == "publish":
        print(
            "TOOLBOX_CONFIRM "
            + json.dumps(
                {"action": "publish", "repo": repo, "files": files.split("\n")}
            ),
            file=sys.stderr,
            flush=True,
        )
    try:
        if input(f"公开发布以上文件须输入 {repo}，回车仅保留本地：").strip() != repo:
            return 2
    except (EOFError, KeyboardInterrupt):
        return 2
    ok, current, _ = sh(["git", "rev-parse", "--verify", "master"], cwd=str(target))
    if not ok or current != revision:
        print("  本地提交已变化，取消公开发布。")
        return 1
    ok, out, err = sh(
        [
            "gh",
            "repo",
            "create",
            repo,
            "--public",
            "--description",
            f"{name} 自学笔记（LaTeX 源码）",
        ]
    )
    if not ok:
        print(f"  × 创建失败：{err}")
        print("  本地仓库已就绪，可稍后手动推送。")
        return 1
    print(f"  {out}")
    add_ok, _, add_err = sh(
        ["git", "remote", "add", "origin", f"git@github.com:{account}/{name}.git"],
        cwd=str(target),
    )
    if add_ok:
        ok, _, err = sh(
            ["git", "push", "origin", f"{revision}:refs/heads/master"], cwd=str(target)
        )
        if ok:
            ok, _, err = sh(
                ["git", "branch", "--set-upstream-to=origin/master", "master"],
                cwd=str(target),
            )
            if not ok:
                print(f"  已推送，上游设置失败：{err}")
                return 1
    else:
        ok, err = False, add_err
    print("  √ 已推送" if ok else f"  × 推送失败：{err}")
    return 0 if ok else 1


def read_abbr(note):
    """读书籍缩写：先看已有的 `<缩写>_Content.md`，再看 `Source.md`
    的「项目资料标识」。
    """
    note = Path(note)
    hits = sorted(note.glob("*_Content.md"))
    if len(hits) == 1:
        return hits[0].name[: -len("_Content.md")]
    src = note / "Source.md"
    if src.is_file():
        for ln in src.read_text(encoding="utf-8", errors="replace").splitlines():
            match = re.match(
                r"^[-*\s]*项目资料标识[：:]\s*([A-Za-z][A-Za-z0-9_-]*)", ln.strip()
            )
            if match:
                return match.group(1)
    return ""


def _fill_materials(note, abbreviation=None, dry=False, drafts=False):
    """给已有笔记补齐 `Materials/` 骨架：每目 `images/`、每节
    `review.md`、`<缩写>_Content.md`。

    只补缺失，不动已有登记。不新建 `record.md`：没有台账就不知道 TeX
    路径，
    凭空补会把编号与正文绑错，这种缺口列出来留人工。
    """
    if not note:
        print("× --materials 后面要给笔记目录名或路径")
        return 1
    path = Path(note)
    if not path.is_dir():
        root = notes_root()
        cand = (root / note) if root else None
        if not (cand and cand.is_dir()):
            print(f"× 找不到笔记目录：{note}")
            return 1
        path = cand
    if not (path / "Materials").is_dir():
        print(f"× {path.name} 下没有 Materials/；新书请用 --outline 从大纲建")
        return 1

    abbr = (abbreviation or read_abbr(path)).strip()
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", abbr or ""):
        print(
            "× 没拿到书籍缩写：用 --abbreviation 给，或让 Source.md 写着「项目资料标识：XXX」"
        )
        return 1

    print(f"补齐 {path.name} 的资料骨架（缩写 {abbr}）：")
    try:
        created, skipped, manual = materials.fill_existing(
            path / "Materials", abbr, drafts=drafts, dry=dry, log=lambda *_: None
        )
    except materials.MaterialsError as error:
        print(f"  × {error}")
        return 1
    if not created:
        print("  （没有缺口，骨架已齐）")
    imgs = [text for text in created if text.endswith("images/.gitkeep")]
    revs = [text for text in created if text.endswith("review.md")]
    rest = [record for record in created if record not in imgs and record not in revs]
    verb = "将补" if dry else "＋"
    if imgs:
        print(
            f"  {verb} images/ 占位 {len(imgs)} 处"
            + (f"：{imgs[0].rsplit('/', 1)[0]} 等" if imgs else "")
        )
    for rel in revs:
        print(f"  {verb} Materials/{rel}")
    for rel in rest:
        print(f"  {verb} Materials/{rel}")
    print(f"  已有 {len(skipped)} 项跳过")
    for item in manual:
        print(f"  ! {item}")
    ok, msg = _run_catalog(path, abbr, dry)
    print(f"  {'√' if ok else '!'} {msg}")
    return 0


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    argv = sys.argv[1:]
    dry = "--dry-run" in argv
    do_push = "--push" in argv
    with_intro = "--intro" in argv  # 骨架里建最外层导引
    with_summary = "--summary" in argv  # 骨架里建各级小结

    def opt(name, default=None):
        if name in argv:
            i = argv.index(name)
            if i + 1 < len(argv) and not argv[i + 1].startswith("--"):
                return argv[i + 1]
            # 选项出现了却没给值：明确提示，避免静默按默认值执行
            print(f"  ! 选项 {name} 缺少参数值，按默认处理")
        return default

    if "--self-test" in argv:
        return materials.self_test()

    template = opt("--template")
    template = (
        Path(template)
        if template
        else WORKSPACE / "Learning/LaTeXTemplate" / "Math-Note"
    )
    outline_file = opt("--outline")
    levels_spec = opt("--levels")
    abbreviation = opt("--abbreviation")

    if "--materials" in argv:
        return _fill_materials(
            opt("--materials"), abbreviation, dry, drafts="--drafts" in argv
        )

    # 无参数 → 交互式引导
    if not argv:
        return _interactive()

    positional = [text for text in argv if not text.startswith("--")]
    # 剔除被 --xxx 消费掉的值，剩下的第一个才是笔记名
    for opt_name in ("--template", "--outline", "--levels", "--abbreviation"):
        val = opt(opt_name)
        if val in positional:
            positional.remove(val)

    meta, tree, levels = {}, [], []
    if outline_file:
        path = Path(outline_file)
        if not path.is_file():
            print(f"× 大纲文件不存在：{path}")
            return 1
        try:
            meta, tree, levels = read_outline_file(path)
        except OutlineError as error:
            print(f"× 大纲有问题：{error}")
            _print_level_presets()
            return 1
    if levels_spec:
        try:
            levels = resolve_levels(levels_spec)
        except OutlineError as error:
            print(f"× {error}")
            _print_level_presets()
            return 1

    name = positional[0] if positional else meta.get("name", "")
    if not name:
        print(
            "× 没给笔记名 —— 写在命令行（`new_note.py 笔记名 …`）或 md 头部的 `name:` 里"
        )
        print(__doc__)
        return 1

    # 层级模式：md 里写的 → 没写就按结构推；
    # 写了但与结构不符也交给它给建议
    # （只有 --levels 是用户显式指定，直接生效，冲突时由下面的
    # check_depth 兜底）
    if tree and not levels_spec:
        if not levels or len(levels) != tree_depth(tree):
            levels = resolve_levels_for_md(outline_file, meta, tree, interact=False)
            if not levels:
                return 1
    if tree:
        bad = check_depth(tree, levels)
        if bad:
            print(f"× {bad}")
            return 1

    root = notes_root()
    if not root:
        print("× 未找到笔记根目录")
        return 1

    return run(
        name,
        template,
        root / name,
        do_push,
        tree,
        levels,
        dry,
        abbreviation=abbreviation or meta.get("abbreviation"),
        with_intro=with_intro,
        with_summary=with_summary,
    )


if __name__ == "__main__":
    sys.exit(main())
