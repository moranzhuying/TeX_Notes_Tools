#!/usr/bin/env python3
"""LaTeX -> Word 预处理：把 Pandoc 认不出的 LaTeX
构造改写成它能处理的形式。

Pandoc 在数学论文上的四个失手点：
  1. tcolorbox 定理环境（\\newtcbtheorem）—— 完全不认，内容会散架
  2. 定理的交叉引用 —— Pandoc 只给 section/figure/table 编号，
     定理上的 \\label 会被丢弃，\\ref 于是退化成裸标签
  3. cleveref 的 \\cref/\\Cref —— 同上
  4. preamble/*.tex 或 structure.sty 的自定义宏 —— 原样留成文本

本脚本的策略：定理按节编号（1.1、1.2…）写成静态文本，并把 label
收集起来，
把 \\ref 直接替换成编号。这样 Word 里的引用是死文本，但内容对、
不会再出乱码。

用法：
  python preprocess.py main.tex -o main_flat.tex
  python preprocess.py main.tex --sty preamble/macros.tex -o main_flat.tex
  python preprocess.py main.tex --pandoc out.docx --reference-doc 学校模板.docx

只依赖标准库。中间产物是纯文本 .tex，可人工复核后再手动跑 pandoc。
"""

import argparse
import os
import re
import subprocess
import sys

# 宏解析

_RE_NEWCMD = re.compile(
    r"\\(?:newcommand|providecommand|renewcommand)\*?"
    r"(?:\{\\([A-Za-z@]+)\}|\\([A-Za-z@]+))"
    r"(?:\[(\d)\])?"
    r"\{((?:[^{}]|\{[^{}]*\})*)\}"
)


def _parse_macros(sty_text):
    """提取无参宏定义，返回 ({名字: 展开体}, [跳过的名字])。"""
    defs, skipped = {}, []
    for match in _RE_NEWCMD.finditer(sty_text):
        name = match.group(1) or match.group(2)
        argc = match.group(3)
        body = match.group(4).strip()
        if (argc and argc != "0") or not body or "#" in body:
            skipped.append(name)
            continue
        defs[name] = body
    return defs, skipped


def _expand_macros(text, defs, rounds=6):
    """反复替换直到收敛，处理 \\N -> \\mathbb{N} 这类链式定义。"""
    total = 0
    for _ in range(rounds):
        changed = 0
        for name, body in defs.items():
            pat = re.compile(r"\\" + re.escape(name) + r"(?![A-Za-z])")
            text, count = pat.subn(lambda _m, value=body: value, text)
            changed += count
        total += changed
        if not changed:
            break
    return text, total


# 环境分类

_RE_TCBTHM = re.compile(
    r"\\newtcbtheorem\s*(?:\[[^\]]*\])?\s*\{([A-Za-z]+)\}\s*\{([^}]*)\}"
)
_RE_TCBBOX = re.compile(r"\\newtcolorbox\s*\{([A-Za-z]+)\}")

_FALLBACK_CN = {
    "theorem": "定理",
    "definition": "定义",
    "lemma": "引理",
    "proposition": "命题",
    "corollary": "推论",
    "remark": "注记",
    "example": "例",
    "proof": "证明",
    "exercise": "习题",
    "answer": "解",
    "solution": "解",
    "hint": "提示",
    "note": "注",
}


def _collect_envs(sty_text):
    """返回 (带编号的定理环境, 不带编号的盒子环境)，都是 {环境名:
    中文名}。
    """
    thm, box = {}, {}
    for match in _RE_TCBTHM.finditer(sty_text):
        name = match.group(1)
        thm[name] = match.group(2).strip() or _FALLBACK_CN.get(name, name)
    for match in _RE_TCBBOX.finditer(sty_text):
        name = match.group(1)
        box[name] = _FALLBACK_CN.get(name, name)
    return thm, box


def _number_theorems(text, thm_envs):
    """按章节给定理编号并写成静态文本，同时收集 {label: 编号}。

    \\begin{theorem}{谱定理}{thm:spec} -> **定理 1.1（谱定理）
    **\\label{thm:spec}

    计数边界不止 `\\section`：只用 `\\chapter` 或 `\\subsection`
    组织正文的笔记，
    原来会把所有定理都算进同一节。带星号的标题（导引 / 小结）
    不推进编号。
    """
    alt = "|".join(re.escape(thm_env) for thm_env in thm_envs)
    token = re.compile(
        r"\\(?P<level>chapter|section|subsection)(?P<star>\*?)\{[^}]*\}"
        r"|\\begin\{(?P<env>"
        + alt
        + r")\}\s*\{(?P<title>[^{}]*)\}\s*\{(?P<label>[^{}]*)\}"
        r"|\\begin\{(?P<bare>" + alt + r")\}"
    )
    order = ("chapter", "section", "subsection")
    state = {"chapter": 0, "section": 0, "subsection": 0, "cnt": 0}
    labels = {}

    def prefix():
        parts = [str(state[lv]) for lv in order if state[lv]]
        return ".".join(parts) if parts else "0"

    def repl(match):
        level = match.group("level")
        if level:
            if not match.group("star"):
                state[level] += 1
                for deeper in order[order.index(level) + 1 :]:
                    state[deeper] = 0
                state["cnt"] = 0
            return match.group(0)
        env = match.group("bare") or match.group("env")
        state["cnt"] += 1
        num = f"{prefix()}.{state['cnt']}"
        cn = thm_envs.get(env, _FALLBACK_CN.get(env, env))
        if match.group("bare"):
            # 无参 \begin{env}：也补上编号并转成静态文本，
            # 否则后面的 \end{env} 会被统一删掉，留下孤立的 \begin
            return "\n\n" + f"**{cn} {num}**" + "\\quad "
        title = match.group("title").strip()
        label = match.group("label").strip()
        if label:
            labels[label] = num
        head = f"**{cn} {num}**" + (f"（{title}）" if title else "")
        tail = f"\\label{{{label}}}" if label else ""
        return "\n\n" + head + "\\quad " + tail

    result = token.sub(repl, text)
    if thm_envs:
        # 定理的 \end 也要吃掉，否则 Pandoc 会撞到孤立的 \end{theorem}
        end_pat = re.compile(r"\\end\{(" + alt + r")\}")
        result = end_pat.sub("\n\n", result)
    return result, labels


def _convert_plain_envs(text, box_envs):
    """无编号盒子环境（proof / answer / hint …）-> 粗体标题段落。"""
    count = 0
    for env, cn in box_envs.items():
        error = re.escape(env)

        def repl_opt(match, value=cn):
            return "\n\n" + f"**{value}（{match.group(1)}）**" + "\\quad "

        text, n1 = re.subn(r"\\begin\{" + error + r"\}\s*\[([^\]]*)\]", repl_opt, text)

        def repl_plain(_m, value=cn):
            return "\n\n" + f"**{value}**" + "\\quad "

        text, n2 = re.subn(r"\\begin\{" + error + r"\}", repl_plain, text)

        end_text = (
            "\n\n"
            + ("$\\square$" if env in ("proof", "answer", "solution", "sketch") else "")
            + "\n\n"
        )
        text, n3 = re.subn(r"\\end\{" + error + r"\}", lambda _m, x=end_text: x, text)
        count += n1 + n2 + n3
    return text, count


# 其余改写


def _fix_cleveref(text):
    r"""把 `\cref`、`\Cref`、`\autoref` 改为 `\ref`。"""
    value = 0
    for cmd in ("cref", "Cref", "autoref", "Autoref", "nameref"):
        text, k = re.subn(
            r"\\" + cmd + r"\{([^}]*)\}",
            lambda match: "\\ref{" + match.group(1) + "}",
            text,
        )
        value += k
    return text, value


def _resolve_refs(text, labels):
    """把已编号定理的 \\ref 替换成编号；查不到的原样留给 Pandoc。"""
    value = 0

    def repl(match):
        nonlocal value
        key = match.group(1).strip()
        if key in labels:
            value += 1
            return labels[key]
        return match.group(0)

    return re.sub(r"\\ref\{([^}]*)\}", repl, text), value


def _fix_unnumbered_section(text):
    """\\unnumberedsection{级别}{标题} -> \\级别*{标题}。"""
    return re.subn(
        r"\\unnumberedsection\s*\{([^{}]*)\}\s*\{([^{}]*)\}",
        lambda match: "\\" + match.group(1).strip() + "*{" + match.group(2) + "}",
        text,
    )


_DROP_CMDS = [
    "medskip",
    "bigskip",
    "smallskip",
    "noindent",
    "indent",
    "centering",
    "raggedright",
    "raggedleft",
    "hfill",
    "hfil",
    "vfill",
    "newpage",
    "clearpage",
    "tableofcontents",
    "maketitle",
    "pagestyle",
    "thispagestyle",
    "phantomsection",
    # ctex / 自定义目录守卫
    "starttoctoc",
    "stoptoc",
    "starttoc",
    "addcontentsline",
]


def _drop_noise(text):
    value = 0
    # 带三个参数的目录登记命令，必须整体删（只删命令名会留下
    # {section}{标题} 残渣）
    text, k0 = re.subn(r"\\addcontentsline\{[^{}]*\}\{[^{}]*\}\{[^{}]*\}", "", text)
    # 多栏环境：Pandoc 不认，拆掉标记即可
    text, k1 = re.subn(r"\\begin\{multicols\}\{[^{}]*\}|\\end\{multicols\}", "", text)
    text, k2 = re.subn(
        r"\\begin\{multicols\*\}\{[^{}]*\}|\\end\{multicols\*\}", "", text
    )
    value += k0 + k1 + k2

    for cmd in _DROP_CMDS:
        text, k = re.subn(r"\\" + cmd + r"\b(\[[^\]]*\])?(\{[^{}]*\})?", "", text)
        value += k
    text, k3 = re.subn(r"\\vspace\*?\{[^{}]*\}", "", text)
    text, k4 = re.subn(r"\\hspace\*?\{[^{}]*\}", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text, value + k3 + k4


def flatten_inputs(
    main_path, root=None, depth=0, seen=None, missing=None, sources=None
):
    """递归展开 \\input / \\include，路径以主文件目录为基准（同
    LaTeX）。
    """
    seen = seen if seen is not None else set()
    missing = missing if missing is not None else []
    root = root or os.path.dirname(os.path.abspath(main_path))
    if sources is not None:
        sources.add(main_path)
    with open(main_path, encoding="utf-8") as source:
        text = source.read()

    def repl(match):
        if match.group("literal") is not None:
            return match.group()
        target = match.group(1).strip()
        if not target.lower().endswith(".tex"):
            target += ".tex"
        path = os.path.normpath(os.path.join(root, target))
        if sources is not None:
            sources.add(path)
        if target.startswith("\\") or not os.path.isfile(path):
            missing.append(("missing", target))
            print(f"  [跳过] 找不到 {target}", file=sys.stderr)
            return ""
        if path in seen or depth > 12:
            missing.append(("cycle-or-depth", target))
            print(f"  [跳过] 循环引用 {target}", file=sys.stderr)
            return ""
        seen.add(path)
        try:
            flattened, _ = flatten_inputs(path, root, depth + 1, seen, missing, sources)
            return flattened
        finally:
            # 用递归栈语义：返回后解除标记，兄弟节点重复 \input
            # 同一文件是合法复用，不该被丢弃
            seen.discard(path)

    # 先处理转义的百分号与注释，再扫描其内容。
    return (
        re.sub(
            r"\\(?:input|include)\s*\{([^}]*)\}|(?P<literal>\\[%\\]|%[^\n]*)",
            repl,
            text,
        ),
        missing,
    )


def _same_target(value, other):
    if os.path.normcase(os.path.realpath(value)) == os.path.normcase(
        os.path.realpath(other)
    ):
        return True
    return (
        os.path.exists(value)
        and os.path.exists(other)
        and os.path.samefile(value, other)
    )


def _strip_preamble(text):
    match = re.search(r"\\begin\{document\}(.*?)\\end\{document\}", text, re.S)
    return match.group(1) if match else text


# 主流程


def main():
    ap = argparse.ArgumentParser(description="LaTeX -> Word 预处理")
    ap.add_argument("tex", help="主 tex 文件")
    ap.add_argument("-o", "--output", help="输出的中间 tex（默认 <名字>_flat.tex）")
    ap.add_argument(
        "--sty",
        help="符号/环境定义文件（默认读同目录 preamble/*.tex，回落 structure.sty）",
    )
    ap.add_argument("--pandoc", metavar="DOCX", help="预处理后直接跑 pandoc 出 docx")
    ap.add_argument("--reference-doc", help="套用 Word 模板样式")
    ap.add_argument(
        "--preview",
        action="store_true",
        help="仅预览展开结果，标明缺项，不写文件或调用 pandoc",
    )
    args = ap.parse_args()

    base = os.path.dirname(os.path.abspath(args.tex))
    if args.sty:
        sty_paths = [args.sty]
    else:
        pdir = os.path.join(base, "preamble")
        if os.path.isdir(pdir):
            sty_paths = [
                os.path.join(pdir, item)
                for item in sorted(os.listdir(pdir))
                if item.endswith(".tex")
            ]
        else:
            sty_paths = [os.path.join(base, "structure.sty")]
    sty_paths = [item for item in sty_paths if os.path.exists(item)]

    macro_defs, skipped = {}, []
    thm_envs, box_envs = {}, {}
    if sty_paths:
        for sty_path in sty_paths:
            with open(sty_path, encoding="utf-8") as source:
                sty_text = source.read()
            md, sk = _parse_macros(sty_text)
            te, be = _collect_envs(sty_text)
            macro_defs.update(md)
            skipped.extend(sk)
            thm_envs.update(te)
            box_envs.update(be)
        print(f"宏解析：{len(macro_defs)} 个可展开，{len(skipped)} 个跳过（带参/复杂）")
        print(
            f"定理环境：{len(thm_envs)} 个带编号，{len(box_envs)} 个盒子 -> "
            + " ".join(f"{k}={value}" for k, value in list(thm_envs.items())[:5])
            + " …"
        )
    else:
        print(
            f"[警告] 没找到 preamble/*.tex 或 {base}/structure.sty，跳过宏展开与定理转换",
            file=sys.stderr,
        )

    sources = set(sty_paths)
    if args.reference_doc:
        sources.add(args.reference_doc)
    flattened, missing_inputs = flatten_inputs(args.tex, sources=sources)
    if args.preview:
        for reason, target in missing_inputs:
            print(f"[预览缺项] {reason}: {target}", file=sys.stderr)
        print(flattened)
        return int(bool(missing_inputs))
    if missing_inputs:
        print(
            f"[中止] 输入展开不完整：{len(missing_inputs)} 项。请补齐输入后重试。",
            file=sys.stderr,
        )
        return 1
    text = _strip_preamble(flattened)

    text, labels = _number_theorems(text, thm_envs)
    text, n_box = _convert_plain_envs(text, box_envs)
    text, n_sec = _fix_unnumbered_section(text)
    text, n_ref = _fix_cleveref(text)
    text, n_macro = _expand_macros(text, macro_defs)
    text, n_resolved = _resolve_refs(text, labels)
    text, n_noise = _drop_noise(text)

    out = args.output or os.path.join(
        base, re.sub(r"\.tex$", "", os.path.basename(args.tex)) + "_flat.tex"
    )
    for destination in (out, args.pandoc):
        if destination is None:
            continue
        if any(_same_target(destination, source) for source in sources):
            print("[中止] 输出不能覆盖输入文件。", file=sys.stderr)
            return 1
        sources.add(destination)
    with open(out, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)

    print(
        f"定理编号 {len(labels)} 个 | 盒子环境 {n_box} 处 | 无编号节 {n_sec} 处 | "
        f"交叉引用 {n_ref} 处 | 宏展开 {n_macro} 次 | 解析 ref {n_resolved} 处"
    )
    print(f"中间文件：{out}")

    if skipped:
        preview = ", ".join("\\" + item for item in skipped[:8])
        print(
            f"未展开的宏（带参数，需人工处理）：{preview}"
            + (" …" if len(skipped) > 8 else "")
        )

    if args.pandoc:
        cmd = ["pandoc", out, "-o", args.pandoc, "--from", "latex", "--to", "docx"]
        if args.reference_doc:
            cmd += ["--reference-doc", args.reference_doc]
        print("执行：", " ".join(cmd))
        result = subprocess.run(cmd)
        if result.returncode == 0:
            print(f"已生成：{args.pandoc}")
        else:
            print(f"pandoc 失败，退出码 {result.returncode}", file=sys.stderr)
            return result.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
