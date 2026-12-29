"""新版工作台共用 TeX 解析与统计；不读取旧面板配置或状态。"""

import re

_THEOREM_ENVS = {
    "definition",
    "axiom",
    "hypothesis",
    "theorem",
    "lemma",
    "proposition",
    "corollary",
    "metatheorem",
    "criteria",
    "problem",
    "example",
    "remark",
    "exercise",
    "algorithm",
    "convention",
    "alarm",
    "sketch",
}


_PROOF_ENVS = {"proof", "sketch"}


_MIN_CHARS = 50


_EMPTY_ENV_CHARS = 20


_TITLE_RE = re.compile(
    r"^\s*\\(part|chapter|section|subsection|subsubsection"
    r"|appendixchapter|appendixsubsection)\b"
)


_COMMENT_RE = re.compile(r"^\s*%")


_BEGIN_RE = re.compile(r"\\begin\{([^}]*)\}")


_END_RE = re.compile(r"\\end\{([^}]*)\}")


_INPUT_PREFIX = "\\input{"


_TITLE_KEYS = (
    "part",
    "chapter",
    "section",
    "subsection",
    "subsubsection",
    "appendixchapter",
    "appendixsubsection",
)


_TITLE_RES = {k: re.compile(r"\\" + k + r"\*?\{(.*)\}\s*$") for k in _TITLE_KEYS}


def parse_inputs(line):
    r"""提取一行中所有 \input{...} 的目标路径。

    必须做花括号配对：路径可能含 LaTeX 花括号，
    例如 ./Content/7_The_additive_groups_R^{n}/index
    """
    out = []
    idx = 0
    while True:
        pos = line.find(_INPUT_PREFIX, idx)
        if pos < 0:
            break
        i = pos + len(_INPUT_PREFIX)
        start = i
        depth = 1
        while i < len(line) and depth > 0:
            if line[i] == "{":
                depth += 1
            elif line[i] == "}":
                depth -= 1
            i += 1
        if depth == 0:
            out.append(line[start : i - 1].strip())
        idx = i
    return out


def take_group(record, start):
    """s[start] 应为 '{'。返回配对组内的内容与结束位置。"""
    depth = 0
    for i in range(start, len(record)):
        if record[i] == "{":
            depth += 1
        elif record[i] == "}":
            depth -= 1
            if depth == 0:
                return record[start + 1 : i], i + 1
    return record[start + 1 :], len(record)


def _unwrap_cmd(text, cmd):
    r"""反复把 \cmd{...} 替换为其参数内容，保留内部文本。"""
    token = cmd + "{"
    for _ in range(200):
        value = text.find(token)
        if value < 0:
            return text
        inner, end = take_group(text, value + len(cmd))
        text = text[:value] + inner + text[end:]
    return text


_ACCENT_MAP = {
    '"': {
        "a": "ä",
        "e": "ë",
        "i": "ï",
        "o": "ö",
        "u": "ü",
        "y": "ÿ",
        "A": "Ä",
        "E": "Ë",
        "I": "Ï",
        "O": "Ö",
        "U": "Ü",
    },
    "'": {
        "a": "á",
        "e": "é",
        "i": "í",
        "o": "ó",
        "u": "ú",
        "y": "ý",
        "c": "ć",
        "n": "ń",
        "s": "ś",
        "z": "ź",
        "A": "Á",
        "E": "É",
        "I": "Í",
        "O": "Ó",
        "U": "Ú",
        "C": "Ć",
        "N": "Ń",
    },
    "`": {
        "a": "à",
        "e": "è",
        "i": "ì",
        "o": "ò",
        "u": "ù",
        "A": "À",
        "E": "È",
        "I": "Ì",
        "O": "Ò",
        "U": "Ù",
    },
    "^": {
        "a": "â",
        "e": "ê",
        "i": "î",
        "o": "ô",
        "u": "û",
        "A": "Â",
        "E": "Ê",
        "I": "Î",
        "O": "Ô",
        "U": "Û",
    },
    "~": {"a": "ã", "n": "ñ", "o": "õ", "A": "Ã", "N": "Ñ", "O": "Õ"},
}


_MATH_CMDS = {
    "leq": "≤",
    "le": "≤",
    "leqslant": "≤",
    "geq": "≥",
    "ge": "≥",
    "geqslant": "≥",
    "neq": "≠",
    "ne": "≠",
    "equiv": "≡",
    "approx": "≈",
    "sim": "∼",
    "simeq": "≃",
    "cong": "≅",
    "propto": "∝",
    "ll": "≪",
    "gg": "≫",
    "prec": "≺",
    "succ": "≻",
    "subset": "⊂",
    "supset": "⊃",
    "subseteq": "⊆",
    "supseteq": "⊇",
    "in": "∈",
    "notin": "∉",
    "ni": "∋",
    "cup": "∪",
    "cap": "∩",
    "setminus": "∖",
    "emptyset": "∅",
    "varnothing": "∅",
    "times": "×",
    "cdot": "·",
    "div": "÷",
    "boxplus": "⊞",
    "boxminus": "⊟",
    "boxtimes": "⊠",
    "boxdot": "⊡",
    "bigboxplus": "⊞",
    "bigoplus": "⨁",
    "bigotimes": "⨂",
    "bigodot": "⨀",
    "bigcup": "⋃",
    "bigcap": "⋂",
    "bigvee": "⋁",
    "bigwedge": "⋀",
    "biguplus": "⨄",
    "coprod": "∐",
    "iint": "∬",
    "iiint": "∭",
    "pm": "±",
    "mp": "∓",
    "otimes": "⊗",
    "oplus": "⊕",
    "ominus": "⊖",
    "ast": "∗",
    "star": "⋆",
    "circ": "∘",
    "bullet": "•",
    "wedge": "∧",
    "vee": "∨",
    "land": "∧",
    "lor": "∨",
    "neg": "¬",
    "to": "→",
    "mapsto": "↦",
    "gets": "←",
    "rightarrow": "→",
    "longrightarrow": "⟶",
    "leftarrow": "←",
    "longleftarrow": "⟵",
    "Rightarrow": "⇒",
    "Leftarrow": "⇐",
    "leftrightarrow": "↔",
    "Leftrightarrow": "⇔",
    "uparrow": "↑",
    "downarrow": "↓",
    "hookrightarrow": "↪",
    "infty": "∞",
    "partial": "∂",
    "nabla": "∇",
    "forall": "∀",
    "exists": "∃",
    "nexists": "∄",
    "sum": "∑",
    "prod": "∏",
    "int": "∫",
    "oint": "∮",
    "angle": "∠",
    "perp": "⊥",
    "parallel": "∥",
    "langle": "⟨",
    "rangle": "⟩",
    "lceil": "⌈",
    "rceil": "⌉",
    "lfloor": "⌊",
    "rfloor": "⌋",
    "sqrt": "√",
    "cdots": "⋯",
    "ldots": "…",
    "dots": "…",
    "vdots": "⋮",
    "ddots": "⋱",
    "prime": "′",
    "deg": "°",
    # 希腊字母
    "alpha": "α",
    "beta": "β",
    "gamma": "γ",
    "delta": "δ",
    "epsilon": "ε",
    "varepsilon": "ε",
    "zeta": "ζ",
    "eta": "η",
    "theta": "θ",
    "Theta": "Θ",
    "iota": "ι",
    "kappa": "κ",
    "lambda": "λ",
    "Lambda": "Λ",
    "mu": "μ",
    "nu": "ν",
    "xi": "ξ",
    "Xi": "Ξ",
    "pi": "π",
    "Pi": "Π",
    "rho": "ρ",
    "sigma": "σ",
    "Sigma": "Σ",
    "tau": "τ",
    "upsilon": "υ",
    "phi": "φ",
    "varphi": "φ",
    "Phi": "Φ",
    "chi": "χ",
    "psi": "ψ",
    "Psi": "Ψ",
    "omega": "ω",
    "Omega": "Ω",
    "Gamma": "Γ",
    "Delta": "Δ",
}


_DROP_CMDS = {
    "left",
    "right",
    "middle",
    "limits",
    "nolimits",
    "displaystyle",
    "textstyle",
    "scriptstyle",
    "scriptscriptstyle",
    "big",
    "Big",
    "bigg",
    "Bigg",
    "bigl",
    "bigr",
    "Bigl",
    "Bigr",
}


_SPACE_CMDS = {
    "quad",
    "qquad",
    "thickspace",
    "medspace",
    "thinspace",
    "enspace",
    "hspace",
    "vspace",
}


def _deaccent(match):
    mark, ch = match.group(1), match.group(2)
    return _ACCENT_MAP.get(mark, {}).get(ch, ch)


def _cmd_text(match):
    name = match.group(1)
    if name in _MATH_CMDS:
        return _MATH_CMDS[name]
    if name in _DROP_CMDS:
        return ""
    if name in _SPACE_CMDS:
        return " "
    return name  # 未知命令：去掉反斜杠、保留名字（如 \R -> R、\Pol -> Pol）


def clean_label(text):
    r"""清理 LaTeX 标题中的装饰命令，得到可显示的纯文本。

    处理 \texorpdfstring{A}{B} -> A、\textbf{} 等装饰命令、
    数集宏与残留括号。
    """
    if not text:
        return ""
    item = text.strip()

    # \texorpdfstring{A}{B} -> A。两个参数是各自独立的括号组，
    # 第二个须整体跳过。
    for _ in range(200):
        value = item.find("\\texorpdfstring{")
        if value < 0:
            break
        first, pos = take_group(item, value + len("\\texorpdfstring"))
        if pos < len(item) and item[pos] == "{":
            _, pos = take_group(item, pos)
        item = item[:value] + first + item[pos:]

    for cmd in (
        "\\textbf",
        "\\textit",
        "\\emph",
        "\\mathrm",
        "\\mathbf",
        "\\mathsf",
        "\\text",
        "\\ensuremath",
        "\\mbox",
    ):
        item = _unwrap_cmd(item, cmd)

    # 数学字体宏一类 \cmd{X} -> X（如 \mathcal{L} -> L、\mathfrak{S} ->
    # S）
    for _ in range(60):
        before = item
        item = re.sub(r"\\[a-zA-Z]+\{([^{}]*)\}", r"\1", item)
        if item == before:
            break

    for cmd in (
        "\\Huge",
        "\\huge",
        "\\Large",
        "\\large",
        "\\normalsize",
        "\\footnotesize",
        "\\small",
        "\\!",
    ):
        item = item.replace(cmd, "")

    item = item.replace("$", "")
    for _ in range(200):
        before = item
        item = re.sub(r"\{([^{}]*)\}", r"\1", item)
        if item == before:
            break
    item = item.replace("{", "").replace("}", "")
    # 重音转义：\"o -> ö、\'e -> é、\`a -> à、\^o -> ô、\~n -> ñ
    item = re.sub(r"\\([\"'`^~])\s*([A-Za-z])", _deaccent, item)
    # 命令：常用数学命令换成符号、纯排版命令删掉、其余去掉反斜杠保留名字
    item = re.sub(r"\\([A-Za-z]+)", _cmd_text, item)
    # 行内间距命令 \  \,  \;  \:  \! -> 空格（随后统一折叠）
    item = re.sub(r"\\([ ,;:!])", " ", item)
    # 其余转义符号：\# \_ \% \& \{ \} -> 字面符号
    item = re.sub(r"\\([#$%&_{}])", r"\1", item)
    return " ".join(item.replace("\\", "").split())


def resolve_target(note_dir, target):
    r"""把 \input 的目标路径解析为实际文件路径。

    不能拿 `Path.suffix` 判断是否要补 `.tex`：`\input` 允许省略扩展名，
    而文件名
    本身可能含点（如 `1_The_complexes_Ku,_K.u,_C,_Ku,_C`），后缀会算成
    `.u,_C,_Ku,_C` 这种伪后缀，于是漏补 `.tex`，
    真实存在的文件被误判成「未建」。
    """
    rel = target.strip()
    while rel.startswith("./"):
        rel = rel[2:]
    path = note_dir / rel
    if path.name.lower().endswith(".tex"):
        return path
    return note_dir / (rel + ".tex")


def strip_comment(line):
    r"""去掉行内注释：从第一个**未转义**的 `%` 起截断。

    LaTeX 里 `\%` 是转义的百分号、不算注释起点。环境统计必须先过这一步
    ——
    否则被 `%` 注释掉的旧环境会被算进 envs，还可能让 `\begin` / `\end`
    配对失衡
    （只注释掉一半时，会报出并不存在的「未配对」硬提示）。
    """
    i, count = 0, len(line)
    while i < count:
        item = line[i]
        if item == "\\":
            i += 2
            continue
        if item == "%":
            return line[:i]
        i += 1
    return line


def file_metrics(path, min_chars=_MIN_CHARS, text=None):
    """统计单个 tex 文件的指标。

    返回 dict，含状态、字符构成、定理环境统计、配对情况等。
    text 可传入已读入的内容，避免重复读取磁盘。
    """
    mapping = {
        "status": "empty",
        "chars": 0,  # 剔除标题/注释/空行后的实质字符数
        "body_chars": 0,  # 环境之外的陈述性文字
        "inner_chars": 0,  # 定理环境内部的字符
        "total_chars": 0,
        "lines": 0,
        "envs": 0,
        "empty_envs": 0,
        "env_names": {},
        "has_proof": False,
        "has_sketch": False,
        "unpaired": False,
        #: 本文件里各标题命令的第一次出现（命令名 → 标题文本），
        #: 供上层按「这本笔记的层级模式」取用：`\section`
        #: 写在某个目录的第一个叶子里
        #: 时，那个叶子自己的标题是 `\subsection`，两者不能混为一谈。
        "titles": {},
    }
    if text is None:
        try:
            # utf-8-sig：无 BOM 时与 utf-8 行为完全一致；有 BOM
            # 时自动剥离。
            # 必需 —— BOM 会让行首锚定判定（`cstrip[:1] == "\\"`、
            # _COMMENT_RE.match）
            # 在首行失效，导致标题文本被计入字数、首行注释/`\input`
            # 的纳入标记判断出错。
            text = path.read_text(encoding="utf-8-sig", errors="ignore")
        except OSError:
            mapping["status"] = "missing"
            return mapping

    mapping["total_chars"] = len(text)
    lines = text.splitlines()
    mapping["lines"] = len(lines)

    depth = 0  # 当前定理环境嵌套深度
    buf = 0  # 当前环境累积字符
    env_stack = []

    def add_text(seg):
        """把一段纯正文按「当前的嵌套深度」归入内层 / 外层，
        并计入总字数。

        只在代码部分（注释已剥掉）上调用，所以行内注释不会污染字数。
        """
        nonlocal buf
        cnt = len(seg)
        if not cnt:
            return
        if depth > 0:
            buf += cnt
            mapping["inner_chars"] += cnt
        else:
            mapping["body_chars"] += cnt
        mapping["chars"] += cnt

    for ln in lines:
        raw = ln.rstrip("\n")
        # 一律只用代码部分：`%` 之后（含整行注释）既不算字数、
        # 也不参与标题与环境识别
        code = strip_comment(raw)
        cstrip = code.strip()
        if not cstrip:
            continue

        # 标题行：先收集各命令的标题（每本笔记按自己的层级模式取用），
        # 文本不计入字数。
        # 「命令出现过」本身就是有用信息（`\appendixchapter{}`
        # 留空标题也是附录），
        # 所以只要匹配到就记下来，哪怕标题文本是空串。
        is_title = False
        if cstrip[:1] == "\\":
            for _k, _rx in _TITLE_RES.items():
                if _k in mapping["titles"]:
                    continue
                _mt = _rx.search(code)
                if _mt:
                    mapping["titles"][_k] = clean_label(_mt.group(1))
            is_title = bool(_TITLE_RE.match(cstrip))

        # 环境开关按**列顺序**处理：同一行里的 `\begin{X}…\end{X}`
        # 也要算对 ——
        # 逐个 finditer 分开跑会把同行环境判成空环境、内容也归错桶。
        # 段间文本按「当时的嵌套深度」进内层（inner）或外层（body）。
        events = []
        if "\\begin{" in code or "\\end{" in code:
            for mm in _BEGIN_RE.finditer(code):
                events.append((mm.start(), mm.end(), "b", mm.group(1)))
            for mm in _END_RE.finditer(code):
                events.append((mm.start(), mm.end(), "e", mm.group(1)))
            events.sort()

        seg_start = 0
        for pos, endpos, kind, name in events:
            if not is_title:
                add_text(code[seg_start:pos].strip())
            seg_start = endpos
            if kind == "b":
                if name in _THEOREM_ENVS:
                    if depth == 0:
                        buf = 0
                    depth += 1
                    env_stack.append(name)
                    mapping["envs"] += 1
                    mapping["env_names"][name] = mapping["env_names"].get(name, 0) + 1
                # 「证明」维度：proof 不在 _THEOREM_ENVS 里（不计入那 17
                # 个），
                # 但它与 sketch 都要能被认出来，所以按 _PROOF_ENVS
                # 单独判。
                if name in _PROOF_ENVS:
                    if name == "proof":
                        mapping["has_proof"] = True
                    else:
                        mapping["has_sketch"] = True
            else:
                if name in _THEOREM_ENVS:
                    if depth > 0:
                        # 用栈比对名字：`\begin{theorem}…\end{lemma}` 在
                        # LaTeX 里是错误
                        if env_stack and env_stack[-1] != name:
                            mapping["unpaired"] = True
                        if env_stack:
                            env_stack.pop()
                        depth -= 1
                        if depth == 0:
                            if buf < _EMPTY_ENV_CHARS:
                                mapping["empty_envs"] += 1
                            buf = 0
                    else:
                        # 栈已空还遇到 `\end`：这一行本身就多了一个 end
                        mapping["unpaired"] = True
        if not is_title:
            add_text(code[seg_start:].strip())

    if depth != 0:
        mapping["unpaired"] = True

    mapping["status"] = "written" if mapping["chars"] > min_chars else "empty"
    return mapping


def scan_main(note_dir, cfg):
    r"""解析 main.tex 的顶层 \input，附带其上方最近的 \part / \chapter /
    \section 标题。

    顶层（部分 / 章）的标题写在 main.tex 里而不是目录中的文件，
    所以必须在这里取 ——
    否则树上那一行只能显示英文目录名。三个命令都记下来，
    由层级模式决定用哪个
    （`\part` 下挂多个 `\input` 的写法里，那些 `\input` 用的是
    `\chapter` 名）。
    """
    mt = note_dir / "main.tex"
    entries = []
    if not mt.exists():
        return entries
    cur = {k: "" for k in ("part", "chapter", "section")}
    for ln in mt.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
        stripped = ln.strip()
        for k in cur:
            mh = _TITLE_RES[k].search(ln)
            if mh:
                cur[k] = clean_label(mh.group(1))
        for text in parse_inputs(ln):
            entries.append(
                {
                    "target": text,
                    "part": cur["part"],
                    "chapter": cur["chapter"],
                    "section": cur["section"],
                    "included": not _COMMENT_RE.match(stripped),
                }
            )
    return entries


def main_headings(note_dir, entries):
    r"""main.tex 里「\input 目标 → 该处各标题命令的值」。

    键与节点的 id 同形（笔记目录内的相对路径），供 apply_levels
    按层级模式取用。
    """
    out = {}
    for entry in entries:
        vals = {k: entry[k] for k in ("part", "chapter", "section") if entry.get(k)}
        if not vals:
            continue
        path = resolve_target(note_dir, entry["target"])
        try:
            rid = str(path.relative_to(note_dir)).replace("\\", "/")
        except ValueError:
            rid = str(path).replace("\\", "/")
        out[rid] = vals
    return out
