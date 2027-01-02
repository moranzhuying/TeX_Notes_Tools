#!/usr/bin/env python3
"""
symbols.py — 笔记符号管理面板（交互式）

直接运行本脚本即进入数字面板，可多选（英文逗号分隔，如 1,3,5）：

    1. 设置笔记文件夹并扫描目录结构 设置根目录；
       扫描并记录目录结构（有哪些子文件夹、
                                      每个子文件夹包含哪些文件），
                                      与上次记录对比，
                                      只更新有差异的部分
    2. 显示子文件夹结构 按英文名排序并编号，输入编号（可多选）
       查看结构详情
    3. 提取各子文件夹的符号 收集子文件夹中模板没有的新符号，记入提取档案
    4. 回填提取的符号 先写入 preamble/macros.tex，再刷新 custom.cwl
    5. 检验并管理符号 检验各笔记正文的引用情况（统计含符号源笔记本身）；
                                  可删除任意现有符号（仍被正文或符号库内
                                  部引用的
                                  先警告），也可就地修改符号的定义 /
                                  参数说明 / 注释
    6. 引入新的记号 向 [模块 VI] 插入定义：先选归属子段（代数 / 几何 /
                                   分析，可输入数字，也可新建子段），
                                   再写入模板，
                                   并刷新 custom.cwl
    7. 退出

配置文件：脚本同目录 symbols.conf（root / template / cwl），
命令行参数优先。
提取档案：脚本同目录 symbols_extract.json
          结构：{ "子文件夹": { "年-月-日": { "命令名": "定义行" } } }
结构档案：脚本同目录 notes_tree.json（记录目录结构，用于对比差异）

命令行模式（不进面板，便于批处理）：
    python symbols.py --all --write        回填、刷新补全、显示差异
    python symbols.py --cwl --write        只刷新 TeXStudio 补全
    python symbols.py --distribute         只显示各笔记与符号源的差异
    python symbols.py --drop NAME --write  删除指定符号

"""

import argparse
import datetime
import json
import os
import pathlib
import re
import subprocess
import sys
from tempfile import mkdtemp

_SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(_SCRIPT_DIR.parent))
import app_paths  # noqa: E402 —— 数据落点与工作区解析
from app_paths import workspace as _workspace  # noqa: E402

_CONF_NAME = "symbols.conf"
_EXTRACT_NAME = "symbols_extract.json"
_TREE_NAME = "notes_tree.json"

#: 配置与两份档案不放程序目录：便携形态是工具目录，安装形态进
#: %LOCALAPPDATA%。
_DATA_DIR = app_paths.data_dir("symbols", ensure=True)

_DEF_RE = re.compile(r"^[ \t]*\\(?:re)?newcommand\*?\{\\([A-Za-z@]+)\}")
# 整行拆解用：缩进 + 前缀（\newcommand{\名字}）+ 最多两段 [..] 参数说明
_DEF_HEAD_RE = re.compile(
    r"^(?P<indent>[ \t]*)(?P<pre>\\(?:re)?newcommand\*?\{\\(?P<name>[A-Za-z@]+)\})"
    r"(?P<params>(?:[ \t]*\[[^\]\n]*\]){0,2})"
)
# 正文里出现的控制序列，用于一次性统计各符号的引用次数
_CMD_OCCUR_RE = re.compile(r"\\([A-Za-z@]+)")
_SEC_START = "[模块 VI]"
_SEC_END = "[模块 VII]"
_CMD_NAME_RE = re.compile(r"^[A-Za-z]+$")
# [模块 VI] 内的编号子段标记，如「% -------- 6.1 代数 --------」
# 要求带 x.y 编号，故不会误匹配「% ---- 射影空间 ----」这类三级标记。
_SUB_SEC_RE = re.compile(r"^%[ \t]*-{3,}[ \t]*(\d+\.\d+)[ \t]+(.+?)[ \t]*-{3,}[ \t]*$")

_AUTO_MARKERS = [
    "# ============ 自动生成段：structure.sty 数学符号 (symbols.py) ============",
    "# ============ 自动生成段：structure.sty 数学符号 (update_cwl.py) ============",
    "# Algebra symbols.",
]

# 不写进补全表的符号（**仍保留在 structure.sty 里**）。
# 用于「内核已有同名命令」的
# 覆盖版：TeXStudio 内置补全表里本就有一条，再登记成 `\X#m` 会与之重复，
# 编辑器会把它当成数学专用命令。目前只排除 \H（\H 是匈牙利重音，
# 内置表按文本命令收录）。
_CWL_SKIP = {"H"}

# LaTeX 内核 / plain TeX 已有定义的名字（文本重音、文本符号、
# 内核数学字形）。
# 拿这些名字做记号**必须** \renewcommand —— \newcommand 会以
# 「! LaTeX Error: Command \X already defined.」直接中止编译
# （2026-09-26 踩：通过选项 6 加 \H 生成了 \newcommand{\H}，9 份
# structure.sty 全部编译失败）。
# 名单只收内核自带的；amssymb 等**宏包**提供的名字不在内（数量太多），
# 万一撞上，把生成的那行手工改成 \renewcommand 即可。
_LATEX_KERNEL = {
    # 文本重音
    "a",
    "b",
    "c",
    "d",
    "H",
    "i",
    "j",
    "k",
    "l",
    "L",
    "o",
    "O",
    "r",
    "t",
    "u",
    "v",
    # 文本符号
    "P",
    "S",
    "ss",
    "aa",
    "AA",
    "ae",
    "AE",
    "oe",
    "OE",
    "dag",
    "ddag",
    "copyright",
    "pounds",
    # 内核数学字形
    "Re",
    "Im",
    "aleph",
    "hbar",
    "imath",
    "jmath",
    "ell",
    "wp",
    "prime",
    "emptyset",
    "infty",
    "partial",
    "nabla",
    "surd",
    "top",
    "bot",
    "angle",
    "triangle",
    "forall",
    "exists",
    "neg",
    "flat",
    "natural",
    "sharp",
}


# 基础 IO


def read_text(path):
    """读文本：优先 UTF-8（含 BOM），失败回退 GBK（Windows 记事本的
    ANSI）。
    """
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as fh:
            return fh.read()
    except UnicodeDecodeError:
        with open(path, "r", encoding="gbk", errors="replace", newline="") as fh:
            return fh.read()


def _write_text(path, text):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def _comment_index(line):
    """返回 LaTeX 注释符 % 的下标；没有注释返回 -1。

    要紧的是数前面连续反斜杠的个数：奇数个（\\%）是转义，偶数个（\\\\%）
    之后
    % 才是注释起点。只看前一个字符会把 \\\\% 判错。
    """
    backslashes = 0
    for i, ch in enumerate(line):
        if ch == "%":
            if backslashes % 2 == 0:
                return i
            backslashes = 0
            continue
        backslashes = backslashes + 1 if ch == "\\" else 0
    return -1


def _split_comment(line):
    """拆成（代码，注释），注释指第一个未被转义的 % 之后的内容。"""
    pct = _comment_index(line)
    if pct < 0:
        return line.rstrip(), ""
    return line[:pct].rstrip(), line[pct + 1 :].strip()


def _stamp():
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S")


def _today():
    return datetime.date.today().strftime("%Y-%m-%d")


def _norm(line):
    return " ".join(line.split())


def _note_root(sty_path):
    """由符号文件路径取笔记根目录：preamble/macros.tex → 上一级；旧
    structure.sty 兼容。
    """
    path = pathlib.Path(sty_path)
    if path.name == "macros.tex" and path.parent.name == "preamble":
        return path.parent.parent
    return path.parent


def _symbol_file(note_dir):
    """笔记的符号组件路径：优先 preamble/macros.tex，旧布局回落
    structure.sty。
    """
    path = pathlib.Path(note_dir)
    new = path / "preamble" / "macros.tex"
    if new.is_file():
        return new
    old = path / "structure.sty"
    return old if old.is_file() else new


def backup(path):
    """在样式树之外保存并验证备份，且保留每次操作前的独立版本。"""
    value = pathlib.Path(path)
    if value.is_symlink():
        raise ValueError(f"拒绝修改链接指向的文件：{value}")
    root = _workspace() / ".workbuddy" / "backup" / "symbols"
    root.mkdir(parents=True, exist_ok=True)
    archive = pathlib.Path(mkdtemp(prefix="change-", dir=root))
    payload = value.read_bytes()
    target = archive / value.name
    with target.open("xb") as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise OSError(f"备份核验失败：{target}")
    print(f"  原文件备份：{target}")
    return target


# 配置


def _load_config():
    conf = _DATA_DIR / _CONF_NAME
    cfg = {}
    if conf.is_file():
        for line in read_text(conf).splitlines():
            line = line.strip()
            if not line or line.startswith("#") or line.startswith(";"):
                continue
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            value = value.strip().strip('"').strip("'")
            if value:
                cfg[key.strip().lower()] = os.path.expandvars(value)
    return cfg, conf


def _save_config(cfg, conf_path):
    lines = [
        "# symbols.py 配置",
        "# 每行格式：键 = 值  以 # 或 ; 开头的行是注释",
        "# 本文件含绝对路径，不要提交到公开仓库",
        "",
        "# 笔记根目录：其下每个含 preamble/macros.tex 的子目录都被视为一本笔记",
        f"root = {cfg.get('root', '')}",
        "",
        "# 符号来源（模板的 preamble/macros.tex）",
        f"template = {cfg.get('template', '')}",
        "",
        "# TeXStudio 补全文件（支持 %APPDATA% 等环境变量）",
        f"cwl = {cfg.get('cwl', '')}",
        "",
        "# 额外忽略的目录名（逗号分隔）：隐藏目录与下划线开头的目录已自动忽略",
        f"ignore = {cfg.get('ignore', '')}",
        "",
    ]
    _write_text(conf_path, "\n".join(lines))


def _default_cwl():
    appdata = os.environ.get("APPDATA")
    if appdata:
        return str(
            pathlib.Path(appdata) / "texstudio" / "completion" / "user" / "custom.cwl"
        )
    return str(_DATA_DIR / "custom.cwl")


def _resolve_root(cli_root, cfg):
    if cli_root:
        return pathlib.Path(cli_root)
    if cfg.get("root"):
        return pathlib.Path(cfg["root"])
    parent = _workspace()  # 工作区根（配置优先）
    try:
        subs = [
            path
            for path in parent.iterdir()
            if path.is_dir()
            and (path / "preamble").is_dir()
            and _symbol_file(path).is_file()
        ]
    except OSError:
        subs = []
    return parent if len(subs) >= 2 else _workspace()


def _resolve_template(cli_template, cfg):
    if cli_template:
        return pathlib.Path(cli_template)
    if cfg.get("template"):
        return pathlib.Path(cfg["template"])
    src = _DATA_DIR / ".cwl_source"
    if src.is_file():
        for line in read_text(src).splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                return pathlib.Path(os.path.expandvars(line))
    for cand in (
        _SCRIPT_DIR / "preamble" / "macros.tex",
        _SCRIPT_DIR / "structure.sty",
    ):
        if cand.is_file():
            return cand
    return None


def _resolve_cwl(cli_cwl, cfg):
    if cli_cwl:
        return pathlib.Path(cli_cwl)
    if cfg.get("cwl"):
        return pathlib.Path(cfg["cwl"])
    return pathlib.Path(_default_cwl())


# 目录结构档案

_COMPILED_SUFFIXES = (
    ".aux",
    ".log",
    ".out",
    ".toc",
    ".lof",
    ".lot",
    ".fls",
    ".fdb_latexmk",
    ".synctex.gz",
    ".synctex",
    ".bbl",
    ".blg",
    ".nav",
    ".snm",
    ".vrb",
    ".idx",
    ".ind",
    ".ilg",
    ".xdv",
    ".run.xml",
    ".pdf",
)


def _is_compiled(name):
    """LaTeX 编译产物：不属于笔记的组成文件。"""
    lower = name.lower()
    return any(lower.endswith(item) for item in _COMPILED_SUFFIXES)


def _is_backup(name):
    """备份文件、编译产物与本工具自身的档案：不计入目录结构。"""
    if ".bak" in name or name.endswith("~"):
        return True
    if name in (_CONF_NAME, _EXTRACT_NAME, _TREE_NAME):
        return True
    return _is_compiled(name)


_IGNORE_EXTRA = set()


def _is_ignored_dir(name):
    """不参与扫描的目录：隐藏目录（.git）、下划线开头（__pycache__、
    _备份 等），
    以及 symbols.conf 中 ignore 项指定的名字。
    """
    if name.startswith(".") or name.startswith("_"):
        return True
    return name in _IGNORE_EXTRA


def _count_files(base):
    """统计 base 下文件数，跳过忽略目录与备份文件。"""
    total = 0
    try:
        for item in base.rglob("*"):
            if not item.is_file():
                continue
            rel = item.relative_to(base)
            if any(_is_ignored_dir(part) for part in rel.parts):
                continue
            if _is_backup(item.name):
                continue
            total += 1
    except OSError:
        pass
    return total


def _scan_tree(root):
    """扫描根目录结构：子文件夹、顶层文件、子目录、文件总数。"""
    folders = {}
    for path in sorted(root.iterdir()):
        if not path.is_dir() or _is_ignored_dir(path.name):
            continue
        try:
            entries = sorted(path.iterdir())
        except OSError:
            continue
        top_files = sorted(
            entry.name
            for entry in entries
            if entry.is_file() and not _is_backup(entry.name)
        )
        subdirs = {}
        for entry in entries:
            if entry.is_dir() and not _is_ignored_dir(entry.name):
                subdirs[entry.name] = _count_files(entry)
        folders[path.name] = {
            "note": (path / "preamble" / "macros.tex").is_file()
            or (path / "structure.sty").is_file(),
            "top_files": top_files,
            "subdirs": subdirs,
            "file_count": _count_files(path),
        }
    return {
        "scanned": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "root": str(root),
        "folders": folders,
    }


def _load_tree():
    path = _DATA_DIR / _TREE_NAME
    if not path.is_file():
        return {}, path
    try:
        return json.loads(read_text(path)), path
    except Exception:
        print("  ! 目录结构档案损坏，按空处理")
        return {}, path


def _save_tree(tree, path):
    _write_text(path, json.dumps(tree, ensure_ascii=False, indent=2) + "\n")


def _compare_tree(old, new):
    """返回（新增文件夹，消失文件夹，有变化的文件夹列表）。"""
    old_f = old.get("folders", {})
    new_f = new.get("folders", {})
    added = sorted(set(new_f) - set(old_f))
    removed = sorted(set(old_f) - set(new_f))
    changed = []
    for name in sorted(set(old_f) & set(new_f)):
        record, count = old_f[name], new_f[name]
        add_f = sorted(
            set(count.get("top_files", [])) - set(record.get("top_files", []))
        )
        del_f = sorted(
            set(record.get("top_files", [])) - set(count.get("top_files", []))
        )
        if (
            add_f
            or del_f
            or record.get("file_count") != count.get("file_count")
            or record.get("subdirs") != count.get("subdirs")
        ):
            changed.append(
                (name, add_f, del_f, record.get("file_count"), count.get("file_count"))
            )
    return added, removed, changed


# 提取档案


def _load_extract():
    path = _DATA_DIR / _EXTRACT_NAME
    if not path.is_file():
        return {}, path
    try:
        return json.loads(read_text(path)), path
    except Exception:
        print("  ! 提取档案损坏，按空处理")
        return {}, path


def _save_extract(data, path):
    _write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


# 符号解析


def _parse_symbols(sty_path):
    """返回 {命令名: (原行, 代码, 注释)}，范围 [模块 VI] 到 [模块 VII]。

    定义体写成多行（`\\newcommand{\\x}[2]{%` 换行续写）时整段收集：
    原行用换行
    连接、代码取各行去注释后的拼接。只认首行的话，
    跨行定义的后半段会被当成
    无主残骸，比对时一律误报「内容有差异」。
    """
    text = read_text(sty_path)
    start = text.find(_SEC_START)
    seg = text[start:] if start != -1 else text
    end = seg.find(_SEC_END)
    if end != -1:
        seg = seg[:end]
    lines = seg.splitlines()
    out = {}
    i = 0
    while i < len(lines):
        match = _DEF_RE.match(lines[i])
        if not match:
            i += 1
            continue
        j = _definition_end(lines, i)
        block = lines[i:j]
        _, comment = _split_comment(lines[i])
        raw = "\n".join(ln.rstrip() for ln in block)
        code = "\n".join(_split_comment(ln)[0].rstrip() for ln in block)
        out[match.group(1)] = (raw, code, comment)
        i = j
    return out


def _find_match_brace(record, start):
    """s[start] 为 '{'，返回与之配对的 '}' 下标；不配对返回 -1。"""
    depth = 0
    i = start
    while i < len(record):
        ch = record[i]
        if ch == "\\":
            i += 2  # 跳过转义对（\{ \} 不参与计数）
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _parse_def_line(line):
    """把一行定义拆成 {indent, pre, name, params, body, comment, gap}；
    拆不开返回 None。

    body 是**去掉外层花括号**的内容；pre 保留原写法（\\newcommand 或
    \\renewcommand），
    params 保留 [1] / [1][默认] 原样，gap 保留定义体与 % 之间的对齐空白
    ——
    符号库里注释是列对齐的，重建时不还原这段空白会把整列挤歪。gap 为
    None 表示
    原本没有注释（与「有注释但零间距」的空串区分开）。
    """
    pct = _comment_index(line)
    head = line if pct < 0 else line[:pct]
    comment = "" if pct < 0 else line[pct + 1 :].strip()
    gap = head[len(head.rstrip()) :] if comment else None
    code = head.rstrip()

    match = _DEF_HEAD_RE.match(code)
    if not match:
        return None
    pos = match.end()
    while pos < len(code) and code[pos] in " \t":
        pos += 1
    if pos >= len(code) or code[pos] != "{":
        return None
    end = _find_match_brace(code, pos)
    if end < 0:
        return None
    return {
        "indent": match.group("indent"),
        "pre": match.group("pre"),
        "name": match.group("name"),
        "params": match.group("params").strip(),
        "body": code[pos + 1 : end],
        "comment": comment,
        "gap": gap,
    }


def _build_def_line(info, body=None, params=None, comment=None):
    """按 _parse_def_line 的结构重建一行；未给出的字段沿用原值。"""
    body = info["body"] if body is None else body
    params = info["params"] if params is None else params
    comment = info["comment"] if comment is None else comment
    line = f"{info['indent']}{info['pre']}{params}{{{body}}}"
    if comment:
        gap = info.get("gap")
        # gap 为 None 说明原行没有注释，新加的注释补惯用 4 空格；
        # 空串说明原本就是紧贴写法（}}% 陪核），保持紧贴。
        line += ("    " if gap is None else gap) + f"% {comment}"
    return line


def _normalize_params(raw):
    """规范参数说明：'1' -> '[1]'，已带方括号的原样返回，非法输入返回
    None。

    LaTeX 的 \\newcommand 参数说明只能是 1-9
    的数字（可再加一段默认值），写成
    「a」「0」会生成编译不过的定义，所以这里做校验而不是照抄。
    """
    raw = raw.strip()
    if not raw:
        return ""
    if re.fullmatch(r"[1-9]", raw):
        return f"[{raw}]"
    if re.fullmatch(r"\[[1-9]\](\[[^\]\n]*\])?", raw):
        return raw
    return None


def _has_bare_percent(text):
    """定义体里是否有未转义的 %（LaTeX 会把它后面整行吞成注释）。

    \\% 不算；\\\\% 之后的 % 确实是注释起点，仍算。
    """
    return _comment_index(text) >= 0


def _definition_end(lines, i):
    """返回第 i 行起的定义块之后的行号。

    单行定义返回 i+1；跨行定义（`\\newcommand{\\x}[2]{%` 换行续写）
    会一直吞到
    花括号配平所在行之后，避免删除时留下孤立的代码残骸。
    """
    depth = 0
    started = False
    j = i
    while j < len(lines):
        code, _ = _split_comment(lines[j])
        k = 0
        while k < len(code):
            ch = code[k]
            if ch == "\\":
                k += 2
                continue
            if ch == "{":
                depth += 1
                started = True
            elif ch == "}":
                depth -= 1
            k += 1
        j += 1
        if started and depth <= 0:
            return j
        if not started:
            return j
    return j


def _module_bounds(lines):
    """返回 [模块 VI] 段的 (start, end)；没有 _SEC_END 标记时 end
    取文件末尾。

    preamble/macros.tex 是独立组件，模块 VI 之后不再有 [模块 VII]。
    """
    start = next((i for i, line in enumerate(lines) if _SEC_START in line), None)
    if start is None:
        return None
    end = next((i for i, line in enumerate(lines) if _SEC_END in line), None)
    if end is None:
        end = len(lines)
    if end <= start:
        return None
    return start, end


def _section_marks(lines, start, end):
    """在 lines[start:end] 内查找编号子段，返回 [(编号, 标题,
    标题行索引)]。
    """
    marks = []
    for i in range(start, end):
        match = _SUB_SEC_RE.match(lines[i].rstrip("\r\n"))
        if match:
            marks.append((match.group(1), match.group(2), i))
    return marks


def _parse_sections(sty_path):
    """返回 [模块 VI] 内的编号子段：[(编号, 标题, 标题行索引,
    段结束行索引)]。
    """
    lines = read_text(sty_path).splitlines(keepends=True)
    bounds = _module_bounds(lines)
    if bounds is None:
        return []
    start, end = bounds
    marks = _section_marks(lines, start, end)
    out = []
    for k, (num, title, i) in enumerate(marks):
        nxt = marks[k + 1][2] if k + 1 < len(marks) else end
        out.append((num, title, i, nxt))
    return out


def _next_section_number(sections):
    """按已有子段编号递增，返回新子段应使用的编号（如 6.3 -> 6.4）。"""
    if not sections:
        return "6.1"
    major, minor = sections[-1][0].split(".")
    return f"{major}.{int(minor) + 1}"


def _find_notes(root, template, only=None, exclude=None):
    notes = []
    try:
        entries = sorted(root.iterdir())
    except OSError as exc:
        print(f"  无法读取目录 {root}：{exc}")
        return notes
    for entry in entries:
        if not entry.is_dir() or _is_ignored_dir(entry.name):
            continue
        sty = _symbol_file(entry)
        if not sty.is_file():
            continue
        try:
            if template is not None and sty.resolve() == template.resolve():
                continue
        except OSError:
            pass
        if only and entry.name not in only:
            continue
        if exclude and entry.name in exclude:
            continue
        notes.append((entry.name, sty))
    return notes


def _scan_targets(root, template, notes):
    """统计引用时要看的笔记：_find_notes 的结果，再加符号源自己。

    _find_notes 会跳过与模板同一份 structure.sty
    的目录（那是分发目标的反面），
    但符号源本身就是一本笔记，它的正文引用同样会让删除后的编译失败。
    """
    targets = list(notes)
    if template is None:
        return targets
    src = _note_root(template)
    try:
        inside = src.parent.resolve() == pathlib.Path(root).resolve()
    except OSError:
        return targets
    if inside:
        targets.append((src.name, template))
    return targets


def _diff_notes(template_symbols, notes):
    """比对各笔记与模板，返回 additions / comments / conflicts /
    missing。
    """
    additions, comments, conflicts, missing = {}, {}, [], {}
    for note, sty in notes:
        try:
            symbols = _parse_symbols(sty)
        except Exception as exc:
            print(f"  跳过 {note}：解析失败（{exc}）")
            continue
        for name, (line, code, _) in symbols.items():
            if name in template_symbols:
                tline, tcode, _ = template_symbols[name]
                if _norm(code) != _norm(tcode):
                    conflicts.append((name, note, line, tline))
                elif _norm(line) != _norm(tline):
                    if name in comments and _norm(comments[name]["line"]) != _norm(
                        line
                    ):
                        conflicts.append((name, note, line, comments[name]["line"]))
                        continue
                    comments.setdefault(name, {"line": line, "sources": []})[
                        "sources"
                    ].append(note)
                continue
            if name in additions:
                if _norm(line) != _norm(additions[name]["line"]):
                    conflicts.append((name, note, line, additions[name]["line"]))
                else:
                    additions[name]["sources"].append(note)
            else:
                additions[name] = {"line": line, "sources": [note]}
        for name in template_symbols:
            if name not in symbols:
                missing.setdefault(name, []).append(note)
    return {
        "additions": additions,
        "comments": comments,
        "conflicts": conflicts,
        "missing": missing,
    }


def _note_text_files(sty_path):
    """一本笔记的正文文件：main.tex 与 Content/ 下全部 .tex。"""
    files = []
    base = _note_root(sty_path)
    main = base / "main.tex"
    if main.is_file():
        files.append(main)
    content = base / "Content"
    if content.is_dir():
        files.extend(sorted(content.rglob("*.tex")))
    return files


def _count_usage(template_symbols, notes):
    """统计每个符号在各笔记正文中的引用次数，返回 {符号名: {笔记名:
    次数}}。

    做法是**单次扫描**每份正文里的全部控制序列再查表；
    逐符号跑正则在大库上
    会慢一个量级（上百符号 × 十几本笔记 × 每本数 MB 正文）。
    """
    counts = {name: {} for name in template_symbols}
    for note, sty in notes:
        tally = {}
        for path in _note_text_files(sty):
            try:
                text = read_text(path)
            except Exception:
                continue
            for cmd in _CMD_OCCUR_RE.findall(text):
                tally[cmd] = tally.get(cmd, 0) + 1
        for name in template_symbols:
            value = tally.get(name, 0)
            if value:
                counts[name][note] = value
    return counts


def _locate_symbol(name, notes, limit=3):
    """定位某个符号的引用位置，返回 [(笔记, 相对路径, 次数)]，最多 limit
    个文件。
    """
    pattern = re.compile(r"\\" + re.escape(name) + r"(?![A-Za-z])")
    hits = []
    for note, sty in notes:
        for path in _note_text_files(sty):
            try:
                count = len(pattern.findall(read_text(path)))
            except Exception:
                continue
            if count:
                hits.append((note, path.relative_to(_note_root(sty)), count))
                if len(hits) >= limit:
                    return hits
    return hits


def _module_vi_lines(sty_path):
    """[模块 VI] 段的原始行（截法与 _parse_symbols 相同）。"""
    text = read_text(sty_path)
    start = text.find(_SEC_START)
    seg = text[start:] if start != -1 else text
    end = seg.find(_SEC_END)
    if end != -1:
        seg = seg[:end]
    return seg.splitlines()


def _library_usage(sty_path):
    """[模块 VI] 段内各符号被引用的次数（含跨行续行），
    排除定义行自身的命令名。

    正文里没人用、但符号库内部有定义在调用的宏，删掉同样会让编译失败，
    所以删除前必须把这份引用也算进去。
    """
    tally = {}
    for line in _module_vi_lines(sty_path):
        code, _ = _split_comment(line)
        match = _DEF_RE.match(line)
        if match:
            # 定义行开头的 \newcommand{\名字} 不是「引用」，先抹掉再统计
            code = code.replace("\\" + match.group(1), "", 1)
        for cmd in _CMD_OCCUR_RE.findall(code):
            tally[cmd] = tally.get(cmd, 0) + 1
    return {name: value for name, value in tally.items() if value > 0}


def _library_callers(sty_path, name, limit=6):
    """[模块 VI] 内调用了 name 的定义名；
    跨行定义的续行归到它所属的那条定义。
    """
    callers = []
    owner = None
    for line in _module_vi_lines(sty_path):
        code, _ = _split_comment(line)
        match = _DEF_RE.match(line)
        if match:
            owner = match.group(1)
            code = code.replace("\\" + owner, "", 1)
        if owner is None or owner == name:
            continue
        if name in _CMD_OCCUR_RE.findall(code) and owner not in callers:
            callers.append(owner)
            if len(callers) >= limit:
                break
    return callers


def _rewrite_comment(line, marker):
    """把一行重新拼上注释标记，返回新行。"""
    code, comment = _split_comment(line)
    if comment:
        return f"{code}    % {comment} {marker}"
    return f"{code}    % {marker}"


def _insert_into_symbol_lib(sty_path, new_lines, replace_map=None, section=None):
    """向 [模块 VI] 插入 new_lines；replace_map 为 {命令名: 新行}。

    section=None              -> 追加到 [模块 VI] 末尾（默认）
    section=("num", "6.3")    -> 插到编号 6.3 的子段内最后一个定义之后
    section=("new", "6.4 拓扑") -> 在 [模块 VI]
    末尾新建该子段并在其中写入
    """
    text = read_text(sty_path)
    lines = text.splitlines(keepends=True)
    bounds = _module_bounds(lines)
    if bounds is None:
        return False
    start, end = bounds
    if replace_map:
        i = start
        while i < end:
            match = _DEF_RE.match(lines[i])
            if match and match.group(1) in replace_map:
                keep = "\r\n" if lines[i].endswith("\r\n") else "\n"
                blk_end = _definition_end(lines, i)
                # 新定义本身也可能是多行：拆成多行元素，
                # 后面的行号才不跑偏
                repl = replace_map[match.group(1)].splitlines() or [""]
                lines[i:blk_end] = [record + keep for record in repl]
                end += len(repl) - (blk_end - i)
                i += len(repl)
                continue
            i += 1
    eol = "\r\n" if "\r\n" in text else "\n"
    payload = []
    for item in new_lines:
        for piece in item.splitlines() or [""]:
            payload.append(piece + eol)

    if section and section[0] == "num" and payload:
        marks = _section_marks(lines, start, end)
        hit = next((mark for mark in marks if mark[0] == section[1]), None)
        if hit is None:
            return False
        idx = marks.index(hit)
        sec_end = marks[idx + 1][2] if idx + 1 < len(marks) else end
        defs = [i for i in range(hit[2], sec_end) if _DEF_RE.match(lines[i])]
        at = _definition_end(lines, max(defs)) if defs else hit[2]
    elif section and section[0] == "new" and payload:
        at = end
        while at - 1 > start and lines[at - 1].lstrip().startswith("% ==="):
            at -= 1
        while at - 1 > start and not lines[at - 1].strip():
            at -= 1
        # 前置一个空行；原有空行留在 payload 之后，保持模块 VI
        # 的收尾风格
        payload = [eol, f"% -------- {section[1]} --------" + eol] + payload
    else:
        defs = [i for i in range(start, end) if _DEF_RE.match(lines[i])]
        at = _definition_end(lines, max(defs)) if defs else end

    if not payload:
        backup(sty_path)
        _write_text(sty_path, "".join(lines))
        return True
    lines = lines[:at] + payload + lines[at:]
    backup(sty_path)
    _write_text(sty_path, "".join(lines))
    return True


def show_distribution_plan(template_path, notes):
    """查看差异并提示使用现有的样式计划和执行工具。"""
    template_text = read_text(template_path)
    changed = []
    skipped = []
    for note, sty in notes:
        try:
            if read_text(sty) != template_text:
                changed.append((note, sty))
        except (OSError, UnicodeDecodeError) as cause:
            skipped.append((note, cause))
            continue
    if skipped:
        print("  ! 以下笔记读取失败：")
        for note, error in skipped:
            print(f"    {note}: {error}")
    for note, _ in changed:
        print(f"  [与符号源不同] {note}")
    if changed:
        print("  同源样式的分发请使用 preamble_sync.py plan/apply。")
        print("  对自定义符号源和非同源目录，先查阅差异再逐个处理。")
    elif not skipped:
        print(f"  符号文件已一致（共 {len(notes)} 个）。")
    return not skipped


def _refresh_cwl(template_path, cwl_path):
    symbols = _parse_symbols(template_path)
    skipped = sorted(symbol for symbol in symbols if symbol in _CWL_SKIP)
    kept = {key: value for key, value in symbols.items() if key not in _CWL_SKIP}
    entries = []
    for name in sorted(kept):
        _, _, comment = kept[name]
        entries.append(rf"\{name}#m {comment}" if comment else rf"\{name}#m")
    section = "\n".join([_AUTO_MARKERS[0]] + entries)

    cwl = pathlib.Path(cwl_path)
    content = read_text(cwl) if cwl.is_file() else ""
    head = content
    tail = ""
    for marker in _AUTO_MARKERS:
        if marker in content:
            head, _, rest = content.partition(marker)
            # 保留标记之后用户自己写的注释/说明；以 \ 开头的是旧自动段，
            # 丢弃
            keep = [
                ln
                for ln in rest.splitlines()
                if ln.strip() and not ln.lstrip().startswith("\\")
            ]
            tail = "\n".join(keep)
            break
    eol = "\r\n" if "\r\n" in content else ("\n" if content else os.linesep)
    cwl.parent.mkdir(parents=True, exist_ok=True)
    backup(cwl) if cwl.is_file() else None
    out = head.rstrip() + eol + eol + section + eol
    if tail:
        out += eol + tail + eol
    _write_text(cwl, out)
    print(f"  已刷新补全：{len(kept)} 个符号 -> {cwl}")
    if skipped:
        print(f"  按 _CWL_SKIP 跳过 {len(skipped)} 个：{' '.join(skipped)}")
    return len(kept)


# 输入辅助


def _clear_screen():
    """清屏，使画面只保留当前选项的内容。"""
    try:
        subprocess.run(
            ["cmd", "/c", "cls"] if os.name == "nt" else ["clear"], check=False
        )
    except Exception:
        print("\n" * 40)


def _ask(prompt, default=None, required=True):
    while True:
        tip = prompt
        if default:
            tip += f"（回车保持 {default}）"
        elif not required:
            tip += "（可选，回车跳过）"
        try:
            value = input(f"  {tip}：").strip()
        except EOFError:
            # 输入流已结束（Ctrl+D 或管道耗尽）：向上抛出，
            # 由面板统一退出，
            # 避免「读出空串 -> 重新提问」造成的死循环。
            print()
            raise
        if value:
            return value
        if default:
            return default
        if not required:
            return ""
        print("  ! 该项为必填，请重新输入。")


def _ask_yes_no(prompt):
    while True:
        try:
            value = input(f"  {prompt} (Y/N)：").strip().upper()
        except EOFError:
            print()
            raise
        if value in ("Y", "YES", "是"):
            return True
        if value in ("N", "NO", "否"):
            return False
        print("  ! 请输入 Y 或 N。")


def _parse_choices(text, max_n):
    parts = [part for part in re.split(r"[,，、\s]+", text.strip()) if part]
    if not parts:
        return None, "没有识别到任何选项"
    out = []
    for part in parts:
        if not part.isdigit():
            return None, f"无法识别：{part}"
        count = int(part)
        if not 1 <= count <= max_n:
            return None, f"选项超出范围：{count}"
        if count not in out:
            out.append(count)
    return out, None


# 各选项动作


def _action_setup(ctx):
    """1. 设置笔记文件夹并扫描目录结构（记录
    结构，只更新有差异的部分）。
    """
    print("\n[1] 设置笔记文件夹并扫描目录结构")
    current = str(ctx["root"])
    path = _ask("请输入笔记文件夹路径", default=current)
    target = pathlib.Path(path.strip('"').strip("'"))
    if not target.is_dir():
        print(f"  ! 目录不存在：{target}")
        return
    ctx["root"] = target
    if str(target) != current:
        ctx["cfg"]["root"] = str(target)
        _save_config(ctx["cfg"], ctx["conf"])
        print(f"  已保存笔记根目录：{target}")
    else:
        print(f"  笔记根目录保持：{target}")

    tree = _scan_tree(target)
    old, archive = _load_tree()
    added, removed, changed = _compare_tree(old, tree)

    print(f"\n  目录结构（{len(tree['folders'])} 个子文件夹）：")
    for name in sorted(tree["folders"]):
        info = tree["folders"][name]
        tag = "笔记" if info["note"] else "非笔记"
        print(f"    [{tag}] {name}")
        print(
            f"        顶层文件 {len(info['top_files'])} 个，"
            f"子目录 {len(info['subdirs'])} 个，合计 {info['file_count']} 个文件"
        )
        if info["subdirs"]:
            brief = "、".join(
                f"{k}({value})" for k, value in list(info["subdirs"].items())[:4]
            )
            more = " …" if len(info["subdirs"]) > 4 else ""
            print(f"        {brief}{more}")

    if not old:
        print("\n  首次扫描，已建立目录结构档案。")
    elif not (added or removed or changed):
        print("\n  目录结构与上次记录一致，无需更新。")
    else:
        print("\n  与上次记录对比，发现以下差异：")
        for name in added:
            print(f"    [新增] {name}")
        for name in removed:
            print(f"    [消失] {name}")
        for name, add_f, del_f, old_n, new_n in changed:
            print(f"    [变化] {name}：文件数 {old_n} -> {new_n}")
            if add_f:
                shown = "、".join(add_f[:8]) + (" …" if len(add_f) > 8 else "")
                print(f"        新增文件：{shown}")
            if del_f:
                shown = "、".join(del_f[:8]) + (" …" if len(del_f) > 8 else "")
                print(f"        消失文件：{shown}")
        print("  正在更新有差异的部分……")

    _save_tree(tree, archive)
    print(f"  目录结构档案已更新：{archive.name}")

    notes = _find_notes(target, ctx["template"])
    if notes:
        template_symbols = _parse_symbols(ctx["template"])
        diff = _diff_notes(template_symbols, notes)
        if diff["additions"]:
            names = "、".join("\\" + k for k in sorted(diff["additions"]))
            print(
                f"  提示：另有 {len(diff['additions'])} 个新符号待提取（{names}），见选项 3"
            )


def _list_subfolders(root):
    """按英文名称排序列出根目录下的子文件夹。"""
    items = []
    try:
        for path in root.iterdir():
            if path.is_dir() and not _is_ignored_dir(path.name):
                items.append(path)
    except OSError:
        pass
    return sorted(items, key=lambda path: path.name)


def _print_subtree(path, prefix=""):
    """递归打印子文件夹树（只列文件夹），直到没有子文件夹为止。"""
    try:
        subs = [
            item
            for item in sorted(path.iterdir())
            if item.is_dir() and not _is_ignored_dir(item.name)
        ]
    except OSError:
        return
    for i, sub in enumerate(subs):
        last = i == len(subs) - 1
        branch = "└─ " if last else "├─ "
        print(f"{prefix}{branch}{sub.name}/  （{_count_files(sub)} 个文件）")
        _print_subtree(sub, prefix + ("    " if last else "│   "))


def _show_folder_detail(path):
    """打印一个子文件夹的结构详情（含递归子文件夹树）。"""
    print(f"\n  ══ {path.name} ══")
    try:
        entries = sorted(path.iterdir())
    except OSError as exc:
        print(f"    ! 无法读取：{exc}")
        return
    files = [
        entry
        for entry in entries
        if entry.is_file()
        and not entry.name.startswith(".")
        and not _is_backup(entry.name)
    ]
    compiled = [
        entry
        for entry in entries
        if entry.is_file()
        and not entry.name.startswith(".")
        and _is_compiled(entry.name)
    ]
    dirs = [
        entry for entry in entries if entry.is_dir() and not _is_ignored_dir(entry.name)
    ]
    if files:
        print(f"    顶层文件 {len(files)} 个：")
        for file in files:
            try:
                size = file.stat().st_size
                print(f"      {file.name}  ({size:,} B)")
            except OSError:
                print(f"      {file.name}")
    else:
        print("    顶层文件：无")
    if compiled:
        print(
            f"    （另有 {len(compiled)} 个编译产物已忽略："
            f"{'、'.join(item.name for item in compiled[:6])}"
            f"{' …' if len(compiled) > 6 else ''}）"
        )

    if dirs:
        print("    子文件夹树：")
        _print_subtree(path)
    else:
        print("    （无子文件夹）")


def _action_show_folder(ctx):
    """2. 显示子文件夹结构（按英文名排序编号，可多选查看）。"""
    print("\n[2] 显示子文件夹结构")
    folders = _list_subfolders(ctx["root"])
    if not folders:
        print(f"  ! {ctx['root']} 下未发现子文件夹。")
        return
    print(f"  笔记根目录：{ctx['root']}")
    for i, folder in enumerate(folders, 1):
        tag = "笔记" if _symbol_file(folder).is_file() else "非笔记"
        print(f"    【{i}】{folder.name}    [{tag}]")

    try:
        raw = input("  请输入编号（可多选，英文逗号分隔；直接回车返回）：").strip()
    except EOFError:
        return
    if not raw:
        return
    choices, err = _parse_choices(raw, len(folders))
    if err:
        print(f"  ! 输入有误：{err}")
        return
    if not choices:
        return
    for idx in choices:
        _show_folder_detail(folders[idx - 1])


def _action_extract(ctx):
    """2. 提取各子文件夹的符号，记入提取档案。"""
    print("\n[3] 提取各子文件夹的符号")
    notes = _find_notes(ctx["root"], ctx["template"])
    if not notes:
        print("  ! 未扫描到子文件夹。")
        return {}
    template_symbols = _parse_symbols(ctx["template"])
    diff = _diff_notes(template_symbols, notes)
    additions = diff["additions"]
    if not additions:
        print("  没有可提取的新符号（各子文件夹与模板一致）。")
        return {}

    data, path = _load_extract()
    day = _today()
    total = 0
    for note in sorted(
        {source for info in additions.values() for source in info["sources"]}
    ):
        bucket = data.setdefault(note, {}).setdefault(day, {})
        for name in sorted(additions):
            if note not in additions[name]["sources"]:
                continue
            bucket[name] = additions[name]["line"]
            total += 1
        print(f"  [{note}] {day} 提取 {len(bucket)} 个符号")
    _save_extract(data, path)
    print(f"  已写入提取档案：{path.name}（本次合计 {total} 条）")
    return additions


def _action_backfill(ctx):
    """3. 回填提取的符号：先 preamble/macros.tex，再 custom.cwl。"""
    print("\n[4] 回填提取的符号")
    data, path = _load_extract()
    pending = {note: days for note, days in data.items() if any(days.values())}
    if not pending:
        print("  ! 尚无提取记录。")
        if _ask_yes_no("是否现在提取各子文件夹的符号？"):
            _action_extract(ctx)
            data, path = _load_extract()
            pending = {note: days for note, days in data.items() if any(days.values())}
        if not pending:
            print("  已跳过回填。")
            return

    template_symbols = _parse_symbols(ctx["template"])
    new_lines, replace_map, skipped = [], {}, []
    # 同一个新符号可能被多本笔记各自提取（档案按「笔记」分桶），
    # 若不按命令名去重，
    # 会在模板里插入多行同名 \newcommand，编译时以「! LaTeX Error:
    # Command \X
    # already defined.」中止。此处只登记首次来源。
    seen_new = set()
    for note in sorted(pending):
        for day in sorted(pending[note]):
            marker = f"提取自 {note}-{day}"
            for name in pending[note][day]:
                line = pending[note][day][name]
                if name in template_symbols:
                    tline = template_symbols[name][0]
                    if marker not in tline:
                        replace_map[name] = _rewrite_comment(line, marker)
                    else:
                        skipped.append(name)
                    continue
                if name in seen_new:
                    continue
                seen_new.add(name)
                new_lines.append(_rewrite_comment(line, marker))

    if not new_lines and not replace_map:
        print("  提取档案中的符号均已在模板中，无需回填。")
    else:
        ok = _insert_into_symbol_lib(ctx["template"], new_lines, replace_map)
        if not ok:
            print("  ! 模板结构异常，已中止。")
            return
        print(
            f"  已写入模板 preamble/macros.tex：新增 {len(new_lines)} 个，"
            f"补注来源 {len(replace_map)} 个"
        )
        notes = _find_notes(ctx["root"], ctx["template"])
        show_distribution_plan(ctx["template"], notes)
    if skipped:
        print(f"  （{len(skipped)} 个符号已标注过来源，未重复处理）")

    _refresh_cwl(ctx["template"], ctx["cwl"])


def _ask_keep(prompt, current, allow_clear=True):
    """回车保持原值；输入 - 清空（allow_clear 时）。"""
    shown = current if current else "无"
    try:
        raw = input(f"  {prompt}（回车保持 {shown}）：").strip()
    except EOFError:
        print()
        raise
    if not raw:
        return current
    if allow_clear and raw == "-":
        return ""
    return raw


def _parse_symbol_choices(raw, names):
    """编号与命令名混选，返回（选中名列表，错误信息）。"""
    parts = [part for part in re.split(r"[,，、\s]+", raw.strip()) if part]
    if not parts:
        return None, "没有识别到任何选项"
    out = []
    for part in parts:
        if part.isdigit():
            count = int(part)
            if not 1 <= count <= len(names):
                return None, f"编号超出范围：{count}"
            picked = names[count - 1]
        else:
            picked = part.lstrip("\\")
            if picked not in names:
                return None, f"符号库中没有：\\{picked}"
        if picked not in out:
            out.append(picked)
    return out, None


def _print_symbol_list(symbols, total, lib):
    """列出符号库清单：编号、命令名、引用次数、定义预览与注释。

    total 是各笔记正文的引用次数，lib 是符号库内部的引用次数（{名字:
    次数}）：
    * 表示两处都没人用，† 表示正文没用但库内还有定义在调用它。
    """
    names = list(symbols)
    # 命令名列宽跟着最长的名字走，否则 \yukina@bigopaux
    # 这类长名会把后面的次数列挤歪
    col = max(14, max((len(item) for item in names), default=0) + 2)
    print(
        f"\n  符号清单（共 {len(names)} 个；"
        f"* = 正文与符号库内部均未引用，† = 仅被符号库内部定义调用）："
    )
    for i, name in enumerate(names, 1):
        line, _, comment = symbols[name]
        info = _parse_def_line(line)
        if info is None:
            body = "（跨行定义，不在此处修改）"
        elif not info["body"].strip():
            body = "（空定义）"
        else:
            body = info["body"].strip()
            if len(body) > 34:
                body = body[:33] + "…"
        value = total.get(name, 0)
        inner = lib.get(name, 0)
        if value:
            mark, tail = " ", ""
        elif inner:
            mark, tail = "†", f"    库内 {inner} 处"
        else:
            mark, tail = "*", ""
        text = f"    {mark}【{i:>3}】{('\\' + name).ljust(col)}{value:>3} 次  {body}"
        if comment:
            text += f"    % {comment}"
        print(text + tail)


def _remove_symbols(ctx, picked, total, scan, notes, lib):
    """从符号库删除指定符号；
    仍被引用（正文或库内定义）的先警告并确认。
    """
    used = [item for item in picked if total.get(item, 0)]
    inner = [item for item in picked if lib.get(item, 0)]
    if used:
        print("\n  ! 以下符号仍被正文引用，删除后编译会报 Undefined control sequence：")
        for item in used:
            print(f"      \\{item}  {total[item]} 次")
            for note, rel, cnt in _locate_symbol(item, scan):
                print(f"          {note}/{rel.as_posix()}  {cnt} 处")
    if inner:
        print("\n  ! 以下符号被符号库内部定义引用，删除后这些定义会一起失效：")
        for item in inner:
            print(f"      \\{item}  库内 {lib[item]} 处")
            for caller in _library_callers(ctx["template"], item):
                print(f"          \\{caller}")
    if used or inner:
        if not _ask_yes_no("  确认删除？（正文引用不会被自动清理）"):
            print("  已取消，未删除任何符号。")
            return

    wanted = set(picked)
    lines = read_text(ctx["template"]).splitlines(keepends=True)
    # 只在 [模块 VI] 内删除，避免连带删掉模块 II–V 里的同名宏
    bounds = _module_bounds(lines)
    lo, hi = bounds if bounds else (0, len(lines))
    keep, removed = [], []
    i = 0
    while i < len(lines):
        match = _DEF_RE.match(lines[i]) if lo <= i < hi else None
        if match and match.group(1) in wanted:
            removed.append(match.group(1))
            i = _definition_end(lines, i)
            continue
        keep.append(lines[i])
        i += 1
    if not removed:
        print("  模板中未找到这些符号。")
        return

    backup(ctx["template"])
    _write_text(ctx["template"], "".join(keep))
    # 同步清掉提取档案里的同名条目，否则下次回填会把刚删的符号又加回来
    if removed:
        data, epath = _load_extract()
        if isinstance(data, dict):
            for key, val in list(data.items()):
                if isinstance(val, dict):
                    for item in removed:
                        val.pop(item, None)
                elif key in removed:
                    data.pop(key, None)
            _save_extract(data, epath)
    print(f"\n  已从符号库删除 {len(removed)} 个符号：")
    for item in removed:
        print(f"      \\{item}")
    show_distribution_plan(ctx["template"], notes)
    _refresh_cwl(ctx["template"], ctx["cwl"])


def _edit_symbols(ctx, picked, template_symbols, notes):
    """就地修改指定符号的定义体 / 参数说明 / 注释。"""
    replace_map = {}
    for name in picked:
        line = template_symbols[name][0]
        info = _parse_def_line(line)
        if info is None:
            print(f"\n  ! \\{name} 这一行拆不开，已跳过：{line}")
            continue
        print(f"\n  修改 \\{name}")
        print(f"    当前：{line}")
        body = _ask_keep("定义体", info["body"], allow_clear=False)
        if not body.strip():
            print("  ! 定义体不能为空，已跳过该符号。")
            continue
        if body.count("{") != body.count("}"):
            print("  ! 花括号不配对，已跳过该符号。")
            continue
        if _has_bare_percent(body):
            print(
                "  ! 定义体里有未转义的 %（LaTeX 会把后面整行当注释），请写成 \\% ，已跳过该符号。"
            )
            continue
        params = _normalize_params(
            _ask_keep("参数说明，如 1；- 表示去掉参数", info["params"])
        )
        if params is None:
            print(
                "  ! 参数说明只能是 1-9 的数字（可写 2 或 [2][默认]），已跳过该符号。"
            )
            continue
        comment = _ask_keep("注释，- 表示清空", info["comment"])
        new_line = _build_def_line(info, body=body, params=params, comment=comment)
        if new_line == line:
            print("    与原行一致，未改动。")
            continue
        print(f"    改为：{new_line}")
        if not _ask_yes_no("  写入吗？"):
            print("    已跳过。")
            continue
        replace_map[name] = new_line

    if not replace_map:
        print("\n  没有需要写入的改动。")
        return
    ok = _insert_into_symbol_lib(ctx["template"], [], replace_map)
    if not ok:
        print("  ! 模板结构异常，已中止。")
        return
    print(f"\n  已修改 {len(replace_map)} 个符号：")
    for line in replace_map.values():
        print(f"    {line}")
    show_distribution_plan(ctx["template"], notes)
    _refresh_cwl(ctx["template"], ctx["cwl"])
    print("  提示：重启 TeXStudio 后补全说明才会更新。")


def _action_manage(ctx):
    """5. 检验并管理符号：查看引用情况，删除任意符号或就地修改。"""
    print("\n[5] 检验并管理符号（删除 / 修改）")
    notes = _find_notes(ctx["root"], ctx["template"])
    try:
        template_symbols = _parse_symbols(ctx["template"])
    except Exception as exc:
        print(f"  ! 解析模板失败：{exc}")
        return
    if not template_symbols:
        print("  ! 模板 [模块 VI] 内未找到符号定义。")
        return

    # notes 是分发目标（不含符号源自己），scan
    # 是统计范围（含符号源自己）。
    # 前置判断看 scan 而不是 notes：只有源笔记、没有分发目标时，
    # 统计照样做得了。
    scan = _scan_targets(ctx["root"], ctx["template"], notes)
    if not scan:
        print("  ! 未扫描到子文件夹。")
        return
    lib = _library_usage(ctx["template"])
    counts = _count_usage(template_symbols, scan)
    total = {name: sum(value.values()) for name, value in counts.items()}
    unused = [
        template_symbol
        for template_symbol in template_symbols
        if total[template_symbol] == 0
    ]

    print(
        f"  共 {len(scan)} 本笔记、{len(template_symbols)} 个符号；"
        f"其中 {len(unused)} 个未被任何笔记正文引用。"
    )
    if unused:
        shown = "、".join("\\" + item for item in unused[:12])
        print(f"  全部未引用：{shown}{' …' if len(unused) > 12 else ''}")
    print("  各笔记未引用数量：")
    for note, _ in scan:
        item = sum(1 for name in template_symbols if counts[name].get(note, 0) == 0)
        print(f"    [{note}] {item} 个")

    _print_symbol_list(template_symbols, total, lib)

    print("\n  输入编号或命令名选择符号（可多选，英文逗号分隔）；直接回车返回：")
    try:
        raw = input("  > ").strip()
    except EOFError:
        return
    if not raw:
        return
    picked, err = _parse_symbol_choices(raw, list(template_symbols))
    if err:
        print(f"  ! {err}")
        return

    print("\n  对选中的符号：")
    for item in picked:
        tail = f"，库内 {lib[item]} 处" if lib.get(item, 0) else ""
        print(f"    \\{item}（正文引用 {total[item]} 次{tail}）")
    print("    1. 删除")
    print("    2. 修改（定义体 / 参数说明 / 注释）")
    print("    0. 取消")
    try:
        action = input("  请选择（0/1/2）：").strip() or "0"
    except EOFError:
        return
    if action == "1":
        _remove_symbols(ctx, picked, total, scan, notes, lib)
    elif action == "2":
        _edit_symbols(ctx, picked, template_symbols, notes)
    else:
        print("  已取消。")


def _choose_section(sections):
    """选择新记号的归属子段。返回（_insert_into_symbol_lib 的 section
    参数，位置描述）。
    """
    print()
    print("  归属子段（[模块 VI] 数学符号定义库）：")
    for idx, (num, title, _, _) in enumerate(sections, 1):
        print(f"    {idx}. {num} {title}")
    new_idx = len(sections) + 1
    print(f"    {new_idx}. 新建子段")
    print("    0. 不分段，直接追加到 [模块 VI] 末尾")
    while True:
        try:
            raw = input("  请选择：").strip()
        except EOFError:
            print()
            raise
        if raw in ("", "0"):
            return None, "末尾（未分段）"
        if not raw.isdigit():
            print("  ! 请输入数字。")
            continue
        count = int(raw)
        if 1 <= count <= len(sections):
            num, title, _, _ = sections[count - 1]
            return ("num", num), f"{num} {title}（段内末尾）"
        if count == new_idx:
            default_num = _next_section_number(sections)
            num = _ask("新子段编号", default=default_num)
            title = _ask("新子段标题（如 拓扑）")
            return ("new", f"{num} {title}"), f"新建子段 {num} {title}"
        print(f"  ! 选项超出范围（0-{new_idx}）。")


def _action_add(ctx):
    """6. 引入新的记号（交互录入，规则同 LaTeX 的
    \\newcommand／\\renewcommand）。
    """
    print("\n[6] 引入新的记号")
    print("  说明：命令名只允许字母；定义不能为空；注释可选。")

    name = ""
    overwrite = False
    while not name:
        raw = _ask("命令名（不含反斜杠，必填）")
        if not raw:
            continue
        candidate = raw.lstrip("\\")
        if not _CMD_NAME_RE.match(candidate):
            print("  ! 命令名只允许英文字母（与 LaTeX 规则一致），请重新输入。")
            continue
        template_symbols = _parse_symbols(ctx["template"])
        if candidate in template_symbols:
            print(f"  ! 命令 \\{candidate} 已存在：{template_symbols[candidate][0]}")
            if not _ask_yes_no("  是否覆盖它的定义？"):
                continue
            overwrite = True
        name = candidate

    definition = ""
    while not definition:
        raw = _ask("定义（必填，例如 \\operatorname{Orb}）")
        if not raw:
            print("  ! 定义为必填，请重新输入。")
            continue
        if raw.count("{") != raw.count("}"):
            print("  ! 花括号不配对，请重新输入。")
            continue
        if _has_bare_percent(raw):
            print(
                "  ! 定义里有未转义的 %（会把后面整行吞成注释），如需百分号请写 \\%。"
            )
            continue
        definition = raw.strip()

    comment = _ask("注释", required=False)

    if overwrite:
        section, where = None, "原位置（覆盖已有定义）"
    else:
        section, where = _choose_section(_parse_sections(ctx["template"]))
    _write_symbol(ctx, name, definition, comment, overwrite, section, where)


def _write_symbol(ctx, name, definition, comment, overwrite, section, where):
    """写入符号源并刷新编辑器补全。"""
    # 覆盖时沿用原定义的前缀（\newcommand / \renewcommand / 带 *
    # 形式），
    # 否则把 \renewcommand 的符号重写成 \newcommand 会在每份
    # structure.sty 报 already defined
    pre = None
    if overwrite:
        old = _parse_symbols(ctx["template"]).get(name)
        if old:
            match = _DEF_HEAD_RE.match(old[0])
            if match:
                pre = match.group("pre")
    if pre:
        line = f"{pre}{{{definition}}}"
    elif name in _LATEX_KERNEL:
        print(f"  · 内核已有 \\{name}，自动改用 \\renewcommand。")
        line = f"\\renewcommand{{\\{name}}}{{{definition}}}"
    else:
        line = f"\\newcommand{{\\{name}}}{{{definition}}}"
    if comment:
        line += f"    % {comment}"

    notes = _find_notes(ctx["root"], ctx["template"])
    ok = _insert_into_symbol_lib(
        ctx["template"],
        [] if overwrite else [line],
        replace_map={name: line} if overwrite else None,
        section=section,
    )
    if not ok:
        print("  ! 模板结构异常（未找到指定子段？），已中止。")
        return False
    print()
    print(f"  已写入模板 [模块 VI]：{where}")
    print(f"    {line}")
    show_distribution_plan(ctx["template"], notes)
    _refresh_cwl(ctx["template"], ctx["cwl"])
    print("  提示：重启 TeXStudio 后即可补全（编辑器只在启动时读取补全文件）。")
    return True


def _action_add_cli(ctx, name, definition, comment, overwrite):
    """非交互地引入一个新记号（给图形面板用）。校验规则与交互版一致。"""
    print("\n[6] 引入新的记号")
    candidate = str(name or "").lstrip("\\").strip()
    if not _CMD_NAME_RE.match(candidate):
        print(f"  ! 命令名只允许英文字母（与 LaTeX 规则一致）：{candidate}")
        return 1
    template_symbols = _parse_symbols(ctx["template"])
    exists = candidate in template_symbols
    if exists and not overwrite:
        print(f"  ! 命令 \\{candidate} 已存在：{template_symbols[candidate][0]}")
        print("  ! 要覆盖请加 --add-overwrite，已跳过。")
        return 1
    definition = str(definition or "").strip()
    if not definition:
        print("  ! 定义不能为空。")
        return 1
    if definition.count("{") != definition.count("}"):
        print("  ! 花括号不配对。")
        return 1
    if _has_bare_percent(definition):
        print("  ! 定义里有未转义的 %（会把后面整行吞成注释），如需百分号请写 \\%。")
        return 1
    written = _write_symbol(
        ctx, candidate, definition, str(comment or ""), exists, None, "末尾（未分段）"
    )
    return 0 if written else 1


# 面板


def _show_panel(ctx):
    notes = _find_notes(ctx["root"], ctx["template"])
    data, _ = _load_extract()
    pending = sum(len(value) for days in data.values() for value in days.values())

    print()
    print("=" * 62)
    print("  笔记符号管理面板")
    print("=" * 62)
    print(f"  笔记根目录：{ctx['root']}")
    print(f"  符号来源　：{ctx['template']}")
    print(f"  补全文件　：{ctx['cwl']}")
    print(f"  子文件夹　：{len(notes)} 个")
    if pending:
        print(f"  待回填　　：提取档案中累计 {pending} 条记录")
    print("-" * 62)
    print("  1. 设置笔记文件夹并扫描目录结构（记录结构，只更新有差异的部分）")
    print("  2. 显示子文件夹结构（按英文名排序编号，可多选查看）")
    print("  3. 提取各子文件夹的符号")
    print("  4. 回填提取的符号（先 preamble/macros.tex，再 custom.cwl）")
    print("  5. 检验并管理符号（看引用情况，删除或修改任意符号）")
    print("  6. 引入新的记号（选归属子段，自动刷新补全）")
    print("  7. 退出")
    print("-" * 62)
    print("  可多选，用英文逗号分隔（如 1,3,5）")


def _run_panel(ctx):
    _clear_screen()
    while True:
        _show_panel(ctx)
        try:
            raw = input("\n  请输入选项：")
        except EOFError:
            print("\n  已退出。")
            return
        raw = raw.strip()
        if not raw:
            continue
        choices, err = _parse_choices(raw, 7)
        if err:
            print(f"  ! 输入有误：{err}")
            try:
                input("  按回车继续…")
            except EOFError:
                return
            continue
        if 7 in choices:
            print("\n  已退出。")
            return
        for choice in choices:
            _clear_screen()
            try:
                if choice == 1:
                    _action_setup(ctx)
                elif choice == 2:
                    _action_show_folder(ctx)
                elif choice == 3:
                    _action_extract(ctx)
                elif choice == 4:
                    _action_backfill(ctx)
                elif choice == 5:
                    _action_manage(ctx)
                elif choice == 6:
                    _action_add(ctx)
            except KeyboardInterrupt:
                print("\n  已中断当前操作。")
            except EOFError:
                print("\n  输入已结束，已退出。")
                return
        try:
            input("\n  按回车返回面板…")
        except EOFError:
            return
        _clear_screen()


# 命令行


def _cli_run(args, ctx):
    notes = _find_notes(ctx["root"], ctx["template"])
    if not notes:
        print("未扫描到子文件夹。")
        return 1
    template_symbols = _parse_symbols(ctx["template"])
    diff = _diff_notes(template_symbols, notes)

    print(f"笔记根目录：{ctx['root']}")
    print(f"符号来源　：{ctx['template']}")
    print(f"子文件夹　：{len(notes)} 个")
    print(f"模板符号　：{len(template_symbols)} 个")
    if diff["additions"]:
        print(f"新增待回填：{'、'.join('\\' + k for k in sorted(diff['additions']))}")
    if diff["comments"]:
        print(f"注释差异　：{len(diff['comments'])} 处")
    if diff["conflicts"]:
        print(f"定义冲突　：{len(diff['conflicts'])} 处（不会自动覆盖）")

    do_m = args.merge or args.all
    do_d = args.distribute or args.all
    do_c = args.cwl or args.all
    do_x = bool(args.drop)
    do_e = args.extract
    do_a = bool(args.add_name)
    # 提取只写工具自己的提取档案、引入记号是显式动作，两者都不受 --write
    # 门控
    if do_e:
        _action_extract(ctx)
    if do_a:
        return _action_add_cli(
            ctx, args.add_name, args.add_def, args.add_comment, args.add_overwrite
        )
    if not (do_m or do_d or do_c or do_x):
        print("\n未指定动作；直接运行脚本可进入交互面板。")
        return 0
    if do_d and not (do_m or do_c or do_x):
        return 0 if show_distribution_plan(ctx["template"], notes) else 1
    if not args.write:
        print("\n预览模式：加 --write 才会写入。")
        if do_d:
            show_distribution_plan(ctx["template"], notes)
        return 0

    if do_m and (diff["additions"] or diff["comments"]):
        marker = f"合并自 {'、'.join(sorted({source for i in diff['additions'].values() for source in i['sources']}))}"
        block = [
            _rewrite_comment(i["line"], marker) for i in diff["additions"].values()
        ]
        repl = {
            k: _rewrite_comment(value["line"], f"更新于 {_today()}")
            for k, value in diff["comments"].items()
        }
        if not _insert_into_symbol_lib(ctx["template"], block, repl):
            return 1
        print(f"已回填：新增 {len(block)} 个，注释更新 {len(repl)} 处")
    if do_x:
        text = read_text(ctx["template"])
        lines = text.splitlines(keepends=True)
        wanted = {item.lstrip("\\") for item in args.drop}
        # 与面板同口径：删之前把正文与库内的引用如实报出来。
        # CLI 不拦截（--write 已经是显式确认），
        # 但看不见的风险比面板更该说。
        lib = _library_usage(ctx["template"])
        scan = _scan_targets(ctx["root"], ctx["template"], notes)
        total = {
            key: sum(value.values())
            for key, value in _count_usage(template_symbols, scan).items()
        }
        for name in sorted(wanted):
            if total.get(name, 0):
                print(f"  ! \\{name} 仍被正文引用 {total[name]} 次，删除后会编译报错")
            if lib.get(name, 0):
                callers = _library_callers(ctx["template"], name)
                names = "、".join("\\" + caller for caller in callers) or "（无法定位）"
                print(f"  ! \\{name} 被符号库内 {lib[name]} 处定义调用：{names}")
        kept, removed = [], []
        i = 0
        while i < len(lines):
            match = _DEF_RE.match(lines[i])
            if match and match.group(1) in wanted:
                removed.append(match.group(1))
                i = _definition_end(lines, i)
                continue
            kept.append(lines[i])
            i += 1
        if removed:
            backup(ctx["template"])
            _write_text(ctx["template"], "".join(kept))
            print(f"已删除：{'、'.join('\\' + item for item in removed)}")
        else:
            print("未找到指定符号。")
    if do_c:
        _refresh_cwl(ctx["template"], ctx["cwl"])
    if do_d:
        return 0 if show_distribution_plan(ctx["template"], notes) else 1
    return 0


def main():
    parser = argparse.ArgumentParser(description="笔记符号管理（直接运行进入交互面板）")
    parser.add_argument("--cwl", action="store_true", help="刷新 TeXStudio 补全")
    parser.add_argument("--merge", action="store_true", help="回填：各笔记 -> 模板")
    parser.add_argument(
        "--distribute", action="store_true", help="只比较符号源与各笔记，给出分发入口"
    )
    parser.add_argument("--drop", nargs="*", default=None, help="从模板删除指定符号")
    parser.add_argument(
        "--all", action="store_true", help="回填、刷新补全、显示分发差异"
    )
    parser.add_argument(
        "--extract", action="store_true", help="提取各笔记的新符号到提取档案"
    )
    parser.add_argument("--add-name", help="引入新记号：命令名（不含反斜杠）")
    parser.add_argument("--add-def", help="引入新记号：定义")
    parser.add_argument("--add-comment", help="引入新记号：注释")
    parser.add_argument(
        "--add-overwrite", action="store_true", help="引入新记号时覆盖已有同名定义"
    )
    parser.add_argument("--write", action="store_true", help="真正写入（默认仅预览）")
    parser.add_argument("--root", default=None, help="笔记根目录")
    parser.add_argument("--template", default=None, help="符号来源 preamble/macros.tex")
    parser.add_argument("--cwl-path", default=None, help="TeXStudio 补全文件路径")
    args = parser.parse_args()

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    cfg, conf = _load_config()
    global _IGNORE_EXTRA
    _IGNORE_EXTRA = {
        part.strip() for part in cfg.get("ignore", "").split(",") if part.strip()
    }
    root = _resolve_root(args.root, cfg)
    template = _resolve_template(args.template, cfg)
    cwl = _resolve_cwl(args.cwl_path, cfg)

    if template is None or not template.is_file():
        print("找不到符号来源 preamble/macros.tex。")
        print("请在 symbols.conf 中设置 template，或用 --template 指定。")
        return 1

    ctx = {"root": root, "template": template, "cwl": cwl, "cfg": cfg, "conf": conf}

    has_action = (
        args.cwl
        or args.merge
        or args.distribute
        or args.drop
        or args.all
        or args.extract
        or args.add_name
    )
    if has_action:
        return _cli_run(args, ctx)
    _run_panel(ctx)
    return 0


if __name__ == "__main__":
    sys.exit(main())
