#!/usr/bin/env python3
"""doc_hygiene.py — 文档卫生：过时引用、风格违规、checkpoint 积压。

对象是 checkpoint、`AGENTS.md`、`项目规范.md`、记忆文件、README 与
CHANGELOG。
与 `doc_audit.py` 分工：那个只读体检并报数，这个可以就地改，
并且把失效引用
在库里改到能解析为止。

检查项：

1. `dangling` 正文里被引用的路径、脚本、目录是否还在磁盘上；
   失效的按同名文件
               找到新位置并改写，找不到就把引用换成仍存在的上位目录，
               整行只剩
               该引用时删行，三种处理都进回报。
2. `emoji`     符号徽记与 Emoji，直接删；删空的行走删行流程。
3. `banned` 用户级 `MEMORY.md`「四、禁用清单」一节的禁用清单（旧格式
   `AGENTS.md` 仍兼容），短语表运行时解析，
               不在代码里留副本；句首赘语可以直接去掉，其余只报。
4. `review` 根因叙述、排查过程、已完成任务的过程叙述、箭头速记、
   碎片并列、
               临时待办，一律只报「待核实」，不自动改。
5. `obsolete` checkpoint 的引用是否全部失效、
   文件名里的范围是否还有对应目录；
               单独 `--prune-checkpoints` 只报告，需同时 `--fix` 才删文件。

改写后回读校验 frontmatter、表格列数、`<!-- AUTO:* -->` 标记与标题层级，
任何一项变化就整文件回滚。含「×」断开式敏感词的段落原样跳过。
`项目规范.md` 与 `AGENTS.md` 不删行、不改措辞，只做符号清理与路径替换。

用法：

    python -X utf8 WorkingTools/tools/doc-hygiene/doc_hygiene.py                # 只检查
    python -X utf8 WorkingTools/tools/doc-hygiene/doc_hygiene.py --fix          # 检查并修复
    python -X utf8 WorkingTools/tools/doc-hygiene/doc_hygiene.py --watch --fix  # 常驻
    python -X utf8 WorkingTools/tools/doc-hygiene/doc_hygiene.py --self-test    # 自检
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

_HOME = Path(os.path.expanduser("~"))
_WORKBUDDY = _HOME / ".workbuddy"

_SKIP_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    "build",
    "media",
    ".venv",
    "envs",
    "dist",
    "cache",
    "backup",
    "_archive",
    "binaries",
    "materials-pages",
    "testbed",
    ".pytest_cache",
    "site-packages",
}
_PROTECTED = {"AGENTS.md", "项目规范.md"}
_BOOK_REL = ("Content/", "Materials/", "failures/", "alarm/")
_PATH_PREFIX = (
    ".workbuddy/",
    "WorkingTools/",
    "outputs/",
    "Learning/LaTeXNotes/",
    "Learning/LaTeXTemplate/",
    "Materials/",
    "tmp/",
    "data/",
    "School/Exam/",
    "School/Thesis/",
    "Work/TeachingDesign/",
    "Learning/RefResult/",
    "SkillProjects/",
    "Content/",
    "failures/",
)
_PLACEHOLDER = re.compile(r"[<>{}*$]|YYYY|\.\.\.|xxx|Xxx|Cxx|Sxx|Nxx")
_SENSITIVE = re.compile(r"\S×\S")
_EXEMPT_LINE = re.compile(r"不存在|已删|旧版|旧名|改名|作废|原先|历史|勿照此")

_EMOJI = re.compile(
    "[\U0001f000-\U0001faff\u2600-\u27bf\u2b00-\u2bff\ufe0f\u200d\u20e3]"
)
_INLINE_CODE = re.compile(r"`([^`\n]+)`")
_ABS_PATH = re.compile(r"(?<![\w`])([A-Za-z]:[\\/][^\s`|<>\"'）)，。；]+)")
_HOME_PATH = re.compile(r"(?<![\w`])(~/[^\s`|<>\"'）)，。；]+)")

_PREFIX_WORDS = (
    "值得注意的是",
    "需要说明的是",
    "简而言之",
    "总的来说",
    "从严格意义上讲",
)
_RULE_LINE = re.compile(r"禁用词：|禁用短语|本规则不受限")
_REVIEW_PATTERNS = (
    ("根因叙述", re.compile(r"(是因为|原因是|根因|问题出在)")),
    (
        "排查过程",
        re.compile(r"(先|首先).{0,30}(然后|接着|再|又).{0,50}(最后|才发现|发现)"),
    ),
    ("过程叙述", re.compile(r"^(已经|已|都)(完成|做完|搞定|处理完)")),
    ("箭头速记", re.compile(r"(→|⇒)")),
    ("碎片并列", re.compile(r"｜.*｜")),
    ("临时待办", re.compile(r"\bTODO\b|临时方案|暂时绕过")),
)

_LABEL = {
    "dangling": "失效引用",
    "emoji": "符号",
    "banned": "禁用表述",
    "review": "待核实",
    "obsolete": "过时检查点",
}


@dataclass
class _Issue:
    code: str
    path: Path
    line: int
    text: str
    hint: str = ""
    fixed: str = ""


@dataclass
class _Result:
    issues: list[_Issue] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)
    written: int = 0
    rolled_back: list[str] = field(default_factory=list)
    pruned: list[Path] = field(default_factory=list)

    def fails(self) -> list[_Issue]:
        return [
            i for i in self.issues if i.code in ("dangling", "obsolete") and not i.fixed
        ]


# 读写


def read_text(path: Path) -> str:
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as handle:
        return handle.read()


def _write_text(path: Path, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def _fingerprint(text: str):
    """结构指纹：frontmatter 闭合行、AUTO
    标记、标题层级、表格每行列数。
    """
    lines = text.splitlines()
    fm = None
    if lines and lines[0].strip() == "---":
        fm = -1
        for j in range(1, len(lines)):
            if lines[j].strip() in ("---", "..."):
                fm = j
                break
    auto = tuple(re.findall(r"<!--\s*AUTO:[^>]*?-->", text))
    heads = tuple(re.findall(r"^(#{1,6})\s", text, re.M))
    tables = tuple(ln.count("|") for ln in lines if ln.lstrip().startswith("|"))
    return fm, auto, heads, tables


# 规则表


def _norm(text: str) -> str:
    return re.sub(r"[\s，。、；：！？,.;:!?\"'“”‘’（）()《》\[\]—…\-]", "", text)


def _phrase_pat(item: str) -> re.Pattern:
    parts = re.split(r"(xx)", item)
    pat = "".join(".{1,}" if x == "xx" else re.escape(_norm(x)) for x in parts)
    return re.compile("^" + pat + "$")


def _load_banned(root: Path) -> tuple[list[str], list[tuple[str, re.Pattern]]]:
    """禁用清单单源在用户级 MEMORY.md 的「禁用清单」一节；旧格式
    AGENTS.md 仍兼容。
    """
    words: list[str] = []
    phrases: list[tuple[str, re.Pattern]] = []
    path = root / "AGENTS.md"
    if path.is_file():
        text = read_text(path)
        for ln in text.splitlines():
            if ln.startswith("禁用词："):
                words += [
                    part.strip()
                    for part in ln.split("：", 1)[1].split("、")
                    if part.strip()
                ]
        match = re.search(r"###\s*禁用短语[^\n]*\n(.*?)(?=\n##\s|\Z)", text, re.S)
        if match:
            for ln in match.group(1).splitlines():
                if "｜" not in ln:
                    continue
                for item in ln.split("｜"):
                    item = item.strip()
                    if item:
                        phrases.append((item, _phrase_pat(item)))
    if words or phrases:
        return words, phrases
    for up in sorted(_WORKBUDDY.glob("user-*-personal/MEMORY.md")):
        match = re.search(
            r"^##\s*[^\n]*禁用清单[^\n]*\n(.*?)(?=\n##\s|\Z)",
            read_text(up),
            re.S | re.M,
        )
        if not match:
            continue
        for ln in match.group(1).splitlines():
            value = ln.strip()
            bm = re.match(r"^-\s*([^：]+)：(.+)$", value)
            if not bm:
                continue
            cat, rest = bm.group(1).strip(), bm.group(2).strip()
            if cat == "句式":
                continue
            items = [x.strip() for x in rest.split("、") if x.strip()]
            if cat in ("套话与免责", "自称预告"):
                words += [x.rstrip("…") for x in items if x.rstrip("…")]
            else:
                phrases += [(x, _phrase_pat(x)) for x in items]
        if words or phrases:
            break
    return words, phrases


# 路径


class _Index:
    """基名到全部同名文件，用于给失效引用找新位置。"""

    def __init__(self, roots: list[Path]) -> None:
        self.by_name: dict[str, list[Path]] = {}
        for root in roots:
            if not root.exists():
                continue
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [
                    dirname for dirname in dirnames if dirname.lower() not in _SKIP_DIRS
                ]
                for fn in filenames:
                    self.by_name.setdefault(fn.lower(), []).append(Path(dirpath) / fn)

    def find(self, base: str) -> list[Path]:
        return self.by_name.get(base.lower(), [])


def _is_placeholder(tok: str) -> bool:
    return bool(_PLACEHOLDER.search(tok)) or "$(" in tok


def _is_example_path(tok: str) -> bool:
    """`D:\\a\\b` 这类单字母层级的示例路径。"""
    return bool(re.match(r"^[A-Za-z]:[\\/][^\\/]{1,2}[\\/][^\\/]{1,3}$", tok))


def _clean(tok: str) -> str:
    return tok.strip().strip("`'\"").rstrip(".,;:)]}、，。；）")


def resolve(root: Path, tok: str, base: Path | None = None) -> bool:
    text = _clean(tok).replace("\\", "/")
    if not text or _is_placeholder(text):
        return True
    if text.startswith("checkpoint-"):
        return (root / ".workbuddy" / text).is_file() or (
            root / ".workbuddy" / text
        ).is_dir()
    if text.startswith("REF-"):
        return (root / ".workbuddy/refs" / text).is_file() or (
            _WORKBUDDY / "refs" / text
        ).is_file()
    if text.startswith("~"):
        return Path(os.path.expanduser(text)).exists()
    if re.match(r"^[A-Za-z]:/", text):
        return Path(text).exists()
    cands: list[Path] = []
    if base is not None:
        path = base.parent
        while True:
            cands.append(path / text)
            if path == path.parent or path == root:
                break
            path = path.parent
    cands.append(root / text)
    for candidate in cands:
        if candidate.exists():
            return True
    if text.startswith(_BOOK_REL):
        notes = root / "Learning/LaTeXNotes"
        if notes.is_dir() and any(
            (path / text).exists() for path in notes.iterdir() if path.is_dir()
        ):
            return True
        tpl = root / "Learning/LaTeXTemplate"
        if tpl.is_dir() and any(
            (path / text).exists() for path in tpl.iterdir() if path.is_dir()
        ):
            return True
    if "/" not in text:
        if (root / ".workbuddy" / text).exists() or (
            _WORKBUDDY / "refs" / text
        ).exists():
            return True
    return False


def _upper_existing(root: Path, tok: str) -> str | None:
    text = _clean(tok).replace("\\", "/")
    if text.startswith("~"):
        path = Path(os.path.expanduser(text))
    elif re.match(r"^[A-Za-z]:/", text):
        path = Path(text)
    else:
        path = root / text
    for _ in range(6):
        path = path.parent
        if not path or path == path.parent:
            return None
        if path.exists():
            try:
                rel = path.relative_to(root).as_posix()
                return "" if rel == "." else rel + "/"
            except ValueError:
                return path.as_posix().rstrip("/") + "/"
    return None


def _looks_path(piece: str) -> bool:
    if not piece or piece.startswith("-") or piece.startswith("--"):
        return False
    if _is_placeholder(piece):
        return False
    if re.match(r"^[A-Za-z]:[\\/]", piece) or piece.startswith("~/"):
        return True
    if "/" not in piece and "\\" not in piece:
        return False
    if piece.startswith(("./", "../")):
        return False
    return bool(re.search(r"\.[A-Za-z0-9]{1,6}$", piece))


def _checked_token(root: Path, tok: str) -> bool:
    """只查带扩展名的文件与已知根前缀的目录；结构说明里的 Summary/
    之类不查。
    """
    text = _clean(tok).replace("\\", "/")
    if not text or _is_placeholder(text):
        return False
    if text.startswith("./") or text.startswith("../"):
        return False
    if re.match(r"^[A-Za-z]:/", text) or text.startswith("~/"):
        return True
    if text.startswith(_PATH_PREFIX):
        return True
    if text.startswith(_BOOK_REL) and re.search(r"\.[A-Za-z0-9]{1,6}$", text):
        return True
    return False


def _path_tokens(line: str) -> list[str]:
    out: list[str] = []
    for match in _INLINE_CODE.finditer(line):
        for piece in re.split(r"\s+", match.group(1)):
            piece = piece.strip("'\"()（）,，;；")
            if _looks_path(piece):
                out.append(piece)
    for pat in (_ABS_PATH, _HOME_PATH):
        for match in pat.finditer(line):
            out.append(match.group(1))
    seen, uniq = set(), []
    for text in out:
        if text not in seen:
            seen.add(text)
            uniq.append(text)
    return uniq


def _resolved(root: Path, tok: str, base: Path, idx: _Index) -> bool:
    """先按路径解析；再按同名文件在库内某处出
    现且尾部一致，判为仍存在。
    """
    if _is_example_path(_clean(tok)):
        return True
    if resolve(root, tok, base):
        return True
    text = _clean(tok).replace("\\", "/")
    return any(
        path.as_posix().endswith(text) for path in idx.find(text.rsplit("/", 1)[-1])
    )


def _replace_token(line: str, old: str, new: str) -> str:
    return line.replace(old, new)


# 目标文件


def _targets(
    root: Path, with_daily: bool = False, with_user: bool = False
) -> list[Path]:
    pats = [
        "AGENTS.md",
        "项目规范.md",
        "README.md",
        "CHANGELOG.md",
        ".workbuddy/checkpoint-*.md",
        ".workbuddy/memory/MEMORY.md",
        "Learning/LaTeXNotes/*/README.md",
        "Learning/LaTeXNotes/*/CHANGELOG.md",
        "Learning/LaTeXTemplate/*/README.md",
        "Learning/LaTeXTemplate/*/CHANGELOG.md",
        "WorkingTools/README.md",
        "WorkingTools/CHANGELOG.md",
    ]
    if with_daily:
        pats.append(".workbuddy/memory/2*.md")
    out: list[Path] = []
    for pat in pats:
        out += [path for path in root.glob(pat) if path.is_file()]
    if with_user and _WORKBUDDY.is_dir():
        out += [path for path in (_WORKBUDDY / "refs").glob("*.md") if path.is_file()]
        out += [
            path for path in _WORKBUDDY.glob("user-*-personal/*.md") if path.is_file()
        ]
    keep = [
        path
        for path in out
        if not any(item in path.as_posix() for item in ("/_archive/", "/backup/"))
    ]
    return sorted(set(keep))


# 单文件处理


def _strip_emoji(line: str) -> str:
    """删徽记与它后面那一个空格，保留行首与列表缩进。

    先把徽记换成占位符，再按占位符删掉后随空格；
    行首缩进后紧跟徽记时整段缩进一并去掉，
    因为那段缩进原本只是为了摆徽记。中文与中文之间被删出的空格收掉，
    避免留下半角空隙。
    """
    text = _EMOJI.sub("\x00", line)
    lead = re.match(r"^([ \t]*)\x00[ \t]?", text)
    if lead:
        text = text[lead.end() :]
    text = re.sub(r"\x00[ \t]?", "", text)
    text = re.sub(
        r"(?<=[\u4e00-\u9fff\u3000-\u303f])[ \t]+(?=[\u4e00-\u9fff\u3000-\u303f])",
        "",
        text,
    )
    return text.rstrip()


def _strip_prefixes(line: str) -> tuple[str, list[str]]:
    hits: list[str] = []
    for item in _PREFIX_WORDS:
        pat = re.compile(r"^(\s*(?:[-*]\s+)?)" + item + r"[，,、:：]\s*")
        if pat.search(line):
            line = pat.sub(r"\1", line)
            hits.append(item)
    return line, hits


def _banned_hits(
    line: str, words: list[str], phrases: list[tuple[str, re.Pattern]]
) -> list[str]:
    hits = [word for word in words if word and word in line]
    flat = _norm(line)
    for raw, pat in phrases:
        if flat and pat.match(flat):
            hits.append(raw)
    return hits


def _review_hits(line: str) -> list[str]:
    out = []
    if line.count("`") >= 2:
        return out
    for name, pat in _REVIEW_PATTERNS:
        if name == "根因叙述" and "根因叙述" in line:
            continue
        if pat.search(line):
            out.append(name)
    return out


def _process_file(
    path: Path, root: Path, idx: _Index, words, phrases, apply: bool
) -> tuple[list[_Issue], list[str]]:
    raw = read_text(path)
    lines = raw.splitlines(keepends=True)
    protected = path.name in _PROTECTED
    issues: list[_Issue] = []
    actions: list[str] = []
    out: list[str | None] = []
    deleted: set[int] = set()
    in_fence = False
    in_rules = False

    for no, ln in enumerate(lines, 1):
        if _SENSITIVE.search(ln):
            out.append(ln)
            continue
        body = ln.rstrip("\r\n")
        eol = ln[len(body) :]
        text = body.strip()
        if text.startswith("```") or text.startswith("~~~"):
            in_fence = not in_fence
            out.append(ln)
            continue
        if in_fence:
            out.append(ln)
            continue
        if re.match(r"^###\s*禁用短语", text) or re.match(
            r"^##\s*[^\n]*禁用清单", text
        ):
            in_rules = True
        elif re.match(r"^##\s", text):
            in_rules = False
        if in_rules or _RULE_LINE.search(text):
            out.append(ln)
            continue

        cur = body

        if _EMOJI.search(cur):
            issues.append(_Issue("emoji", path, no, text, "删符号徽记"))
            if apply:
                cur = _strip_emoji(cur)
                if not cur.strip() and not protected:
                    deleted.add(no)
                    out.append(None)
                    actions.append(f"{path.name}:{no} 删整行（只剩符号）")
                    continue

        for hit in _banned_hits(cur, words, phrases):
            issues.append(_Issue("banned", path, no, text, f"禁用表述：{hit}"))
        if apply and not protected:
            cur, removed = _strip_prefixes(cur)
            for hit in removed:
                actions.append(f"{path.name}:{no} 去掉句首赘语「{hit}」")

        for name in _review_hits(cur):
            issues.append(_Issue("review", path, no, text, name))

        dangling = (
            []
            if (_EXEMPT_LINE.search(text) or path.name == "CHANGELOG.md")
            else [
                path
                for path in _path_tokens(cur)
                if _checked_token(root, path) and not _resolved(root, path, path, idx)
            ]
        )
        for tok in dangling:
            base = _clean(tok).replace("\\", "/").rsplit("/", 1)[-1]
            cands = [path for path in idx.find(base) if path.is_file() or path.is_dir()]
            if len(cands) == 1 and not protected:
                try:
                    new = cands[0].relative_to(root).as_posix()
                except ValueError:
                    new = cands[0].as_posix()
                if _clean(tok).startswith("~") or re.match(r"^[A-Za-z]:", _clean(tok)):
                    new = cands[0].as_posix()
                hint = f"移到 {new}"
                issues.append(_Issue("dangling", path, no, text, hint))
                if apply:
                    cur = _replace_token(cur, tok, new)
                    actions.append(f"{path.name}:{no} 引用改到 {new}")
                continue
            up = _upper_existing(root, tok)
            is_dir_ref = _clean(tok).endswith(("/", "\\"))
            if up is not None and is_dir_ref and not protected:
                issues.append(_Issue("dangling", path, no, text, f"改指 {up or '.'}"))
                if apply:
                    cur = _replace_token(cur, tok, up or "./")
                    actions.append(f"{path.name}:{no} 引用改指上位目录 {up or '.'}")
                continue
            issues.append(
                _Issue(
                    "dangling",
                    path,
                    no,
                    text,
                    "无替代" + ("（候选 " + str(len(cands)) + " 个）" if cands else ""),
                )
            )
            if apply and not protected:
                rest = cur
                for tok2 in dangling:
                    rest = rest.replace(tok2, "")
                rest = re.sub(r"^[\s\-*>`|]+|[\s`|]+$", "", rest)
                rest = re.sub(r"^(见|参见|详见|原文在|位于)[，,：:\s]*$", "", rest)
                if not rest:
                    deleted.add(no)
                    out.append(None)
                    actions.append(f"{path.name}:{no} 删整行（只有失效引用）")
                    continue

        out.append(cur + eol)

    if apply and (deleted or out != lines):
        new_text = "".join(x for x in out if x is not None)
        kept = "".join(ln for i, ln in enumerate(lines, 1) if i not in deleted)
        if _fingerprint(kept) != _fingerprint(new_text):
            return issues, [f"{path.name} 结构校验不过，已回滚"]
        try:
            _write_text(path, new_text)
            actions.append(f"{path.name} 已写回")
        except OSError as error:
            return issues, [f"{path.name} 写入失败：{error}"]
    return issues, actions


# checkpoint 过期


def _check_obsolete(
    root: Path, apply: bool, prune: bool
) -> tuple[list[_Issue], list[str], list[Path]]:
    issues: list[_Issue] = []
    actions: list[str] = []
    pruned: list[Path] = []
    for path in sorted((root / ".workbuddy").glob("checkpoint-*.md")):
        text = read_text(path)
        toks = [path for ln in text.splitlines() for path in _path_tokens(ln)]
        concrete = [
            tok
            for tok in toks
            if not _is_placeholder(tok) and _checked_token(root, tok)
        ]
        bad = [title for title in concrete if not resolve(root, title, path)]
        stale = False
        hint = ""
        if concrete and len(bad) == len(concrete):
            stale = True
            hint = f"正文引用 {len(bad)} 个，全部失效"
        match = re.search(r"checkpoint-([A-Za-z0-9-]+)\.md$", path.name)
        if not stale and match:
            slug = match.group(1)
            hits = (
                list(
                    (root / "Learning/LaTeXNotes").glob(
                        f"*/Content/{slug.split('-')[0]}"
                    )
                )
                if slug[:1].isalpha()
                else []
            )
            if slug.upper().startswith("C") and not hits and slug.count("-") >= 1:
                stale = True
                hint = f"范围 {slug} 在 Content 下无对应目录"
        if stale:
            issues.append(_Issue("obsolete", path, 0, path.name, hint))
            if prune and apply:
                pruned.append(path)
                try:
                    path.unlink()
                    actions.append(f"删 {path.relative_to(root).as_posix()}（{hint}）")
                except OSError as error:
                    actions.append(f"{path.name} 删除失败：{error}")
    return issues, actions, pruned


# 运行


def _run_once(
    root: Path,
    apply: bool,
    prune: bool,
    with_daily: bool = False,
    with_user: bool = False,
    only: list[Path] | None = None,
) -> _Result:
    res = _Result()
    words, phrases = _load_banned(root)
    files = only or _targets(root, with_daily, with_user)
    idx = _Index([root, _WORKBUDDY / "refs"])

    for file in files:
        try:
            issues, actions = _process_file(file, root, idx, words, phrases, apply)
        except OSError as error:
            res.issues.append(_Issue("dangling", file, 0, "", f"读不了：{error}"))
            continue
        wrote = any("已写回" in action for action in actions)
        if wrote:
            for i in issues:
                if i.code in ("dangling", "emoji"):
                    i.fixed = "已改"
        res.issues += issues
        res.actions += actions
        if wrote:
            res.written += 1
        res.rolled_back += [action for action in actions if "回滚" in action]

    if not only:
        oi, oa, pr = _check_obsolete(root, apply, prune)
        res.issues += oi
        res.actions += oa
        res.pruned += pr
    return res


def _report(res: _Result, files: int, apply: bool) -> int:
    print(f"对象文件 {files} 份")
    grouped: dict[str, list[_Issue]] = {}
    for i in res.issues:
        grouped.setdefault(i.code, []).append(i)
    for code in ("dangling", "obsolete", "emoji", "banned", "review"):
        items = grouped.get(code, [])
        if not items:
            continue
        print(f"\n[{_LABEL[code]}] {len(items)} 处")
        for i in items[:40]:
            rel = (
                i.path.name
                if i.path.parent.name in ("refs", "memory")
                else i.path.as_posix()
            )
            loc = f"{rel}:{i.line}" if i.line else rel
            tail = f"（{i.hint}）" if i.hint else ""
            print(f"  {loc}  {i.text[:90]}{tail}")
        if len(items) > 40:
            print(f"  另有 {len(items) - 40} 处未列")
    if res.actions:
        print(f"\n[动作] {len(res.actions)} 条")
        for item in res.actions[:40]:
            print(f"  {item}")
    if res.rolled_back:
        print("\n[回滚] 结构校验不过：" + "；".join(res.rolled_back))
    pruned = {path.name for path in res.pruned}
    pending = [
        i
        for i in res.issues
        if (i.code == "dangling" and not i.fixed)
        or (i.code == "obsolete" and i.path.name not in pruned)
    ]
    mode = "已修复" if apply else "只检查，未改动文件"
    print(f"\n结论：{mode}；失效与过期 {len(pending)} 项待处理")
    return 0 if not pending else 1


def _watch(root: Path, args) -> int:
    log = root / ".workbuddy/logs/doc_hygiene.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    print(f"监听中，间隔 {args.interval} 秒，Ctrl-C 退出；日志 {log.as_posix()}")
    seen = {
        path: (path.stat().st_mtime_ns, path.stat().st_size)
        for path in _targets(root, args.with_daily, args.with_user)
    }
    last_full = time.time()
    try:
        while True:
            time.sleep(args.interval)
            cur = {}
            for path in _targets(root, args.with_daily, args.with_user):
                try:
                    st = path.stat()
                    cur[path] = (st.st_mtime_ns, st.st_size)
                except OSError:
                    continue
            changed = [key for key, value in cur.items() if seen.get(key) != value]
            batch = changed
            if not batch and time.time() - last_full > args.full_every:
                batch = list(cur)
                last_full = time.time()
            if batch:
                stamp = time.strftime("%Y-%m-%d %H:%M:%S")
                res = _run_once(
                    root,
                    args.fix,
                    args.prune_checkpoints,
                    args.with_daily,
                    args.with_user,
                    only=batch if changed else None,
                )
                count = len(res.issues)
                line = f"{stamp}  改动 {len(changed)} 份，命中 {count} 处，动作 {len(res.actions)} 条"
                print(line, flush=True)
                with open(log, "a", encoding="utf-8", newline="") as handle:
                    handle.write(line + "\n")
                    for i in res.issues[:60]:
                        handle.write(
                            f"  [{_LABEL[i.code]}] {i.path.name}:{i.line} {i.text[:120]} {i.hint}\n"
                        )
                    for item in res.actions[:60]:
                        handle.write(f"  [动作] {item}\n")
            seen = cur
    except KeyboardInterrupt:
        print("\n已停止监听。")
    return 0


# 自检


def _self_test() -> int:
    import shutil
    import tempfile

    ok = True

    def expect(name: str, cond: bool) -> None:
        nonlocal ok
        print(f"  {name}: {'命中' if cond else '未命中（失败）'}")
        ok = ok and cond

    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "ws"
        (root / ".workbuddy/memory").mkdir(parents=True)
        (root / ".workbuddy/refs").mkdir(parents=True)
        (root / "WorkingTools/tools/demo").mkdir(parents=True)
        (root / "WorkingTools/tools/demo/demo.py").write_text(
            "print(1)\n", encoding="utf-8"
        )
        (root / "WorkingTools/tools/demo/demo.md").write_text(
            "# demo\n", encoding="utf-8"
        )

        (root / "AGENTS.md").write_text(
            "## 表述风格\n\n禁用词：值得注意的是、总的来说、Delve。\n\n"
            "### 禁用短语（2 条）\n\n这句话稳｜行，xxx\n",
            encoding="utf-8",
        )
        (root / ".workbuddy/memory/MEMORY.md").write_text(
            "# 记忆\n\n见 `WorkingTools/tools/demo/moved.md`。\n\n! 只剩符号的一行。\n\n"
            "值得注意的是，编译要跑两遍。\n\n    * ! 嵌套列表项。\n\n"
            "| a | b |\n|---|---|\n| 1 | 2 |\n",
            encoding="utf-8",
        )
        (root / "README.md").write_text(
            "---\ntitle: t\n---\n\n# 标题\n\n这句话稳\n\n排查时先跑了 A，又 grep 了 B，最后发现是编码问题。\n",
            encoding="utf-8",
        )

        idx = _Index([root, _WORKBUDDY / "refs"])
        words, phrases = _load_banned(root)

        mem = root / ".workbuddy/memory/MEMORY.md"
        before = read_text(mem)
        issues, actions = _process_file(mem, root, idx, words, phrases, True)
        after = read_text(mem)
        codes = {i.code for i in issues}
        expect("符号命中", "emoji" in codes)
        expect("禁用词命中", "banned" in codes)
        expect("失效引用命中", "dangling" in codes)
        expect("符号已删", "!" not in after and "√" not in after)
        expect("赘语已去", "值得注意的是" not in after)
        expect("表格保留", after.count("|") == before.count("|"))
        expect("缩进保留", "    * 嵌套列表项。" in after)
        expect(
            "frontmatter 不误伤",
            before.startswith("---") is False or after.startswith("---"),
        )

        rd = root / "README.md"
        issues2, _ = _process_file(rd, root, idx, words, phrases, True)
        codes2 = {i.code for i in issues2}
        expect("过程叙述只报不改", "review" in codes2 and "排查时" in read_text(rd))
        expect(
            "短语命中",
            any(i.code == "banned" and "这句话稳" in i.text for i in issues2),
        )
        expect(
            "frontmatter 保持",
            read_text(rd).replace("\r\n", "\n").startswith("---\ntitle: t\n---"),
        )

        cp = root / ".workbuddy/checkpoint-demo.md"
        cp.write_text(
            "# 检查点\n\n见 `WorkingTools/tools/demo/gone.py`。\n\n见 `outputs/gone2.md`。\n",
            encoding="utf-8",
        )
        oi, oa, pr = _check_obsolete(root, True, True)
        expect("过期检查点命中", any(i.code == "obsolete" for i in oi))
        expect("检查点已删", not cp.exists())

        stem = root / "WorkingTools/tools/demo/demo.md"
        issues3, _ = _process_file(stem, root, idx, words, phrases, True)
        expect("现存引用不误报", not [i for i in issues3 if i.code == "dangling"])

        bad = root / "bad.md"
        bad.write_text(
            "---\ntitle: x\n- `WorkingTools/tools/demo/no.md`\n---\n\n# h\n",
            encoding="utf-8",
        )
        _process_file(bad, root, idx, words, phrases, True)
        expect("frontmatter 内不删行", read_text(bad).count("---") == 2)

        shutil.rmtree(root, ignore_errors=True)

    print("自检", "通过" if ok else "不通过")
    return 0 if ok else 1


# 入口


def _interactive(root: Path, args) -> int:
    while True:
        print("=" * 56)
        print("  文档卫生")
        print("=" * 56)
        print("  1. 检查（不改文件）")
        print("  2. 检查并修复")
        print("  3. 常驻监听（改动即检查）")
        print("  4. 退出")
        try:
            text = input("\n  选择（回车退出）: ").strip()
        except (EOFError, KeyboardInterrupt):
            return 0
        if text in ("", "4"):
            return 0
        if text == "1":
            _report(
                _run_once(root, False, False, args.with_daily, args.with_user),
                len(_targets(root, args.with_daily, args.with_user)),
                False,
            )
        elif text == "2":
            _report(
                _run_once(
                    root, True, args.prune_checkpoints, args.with_daily, args.with_user
                ),
                len(_targets(root, args.with_daily, args.with_user)),
                True,
            )
        elif text == "3":
            _watch(root, args)


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description="文档卫生检查与修复")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[3]))
    ap.add_argument("--fix", action="store_true", help="执行确定性修改")
    ap.add_argument(
        "--prune-checkpoints", action="store_true", help="删除判定为过期的检查点（需同时 --fix）"
    )
    ap.add_argument("--watch", action="store_true", help="常驻监听")
    ap.add_argument("--menu", action="store_true", help="进入交互菜单")
    ap.add_argument("--interval", type=float, default=2.0)
    ap.add_argument(
        "--full-every", type=float, default=600.0, help="空闲时全量重扫间隔（秒）"
    )
    ap.add_argument("--with-daily", action="store_true", help="连每日记忆一起扫")
    ap.add_argument(
        "--with-user", action="store_true", help="连用户级 refs 与个人记忆一起扫"
    )
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        return _self_test()
    root = Path(args.root)
    if not (root / "AGENTS.md").is_file():
        print(f"根目录不对，找不到 AGENTS.md：{root}")
        return 2
    if args.watch:
        return _watch(root, args)
    if args.menu:
        return _interactive(root, args)
    rep = _run_once(
        root, args.fix, args.prune_checkpoints, args.with_daily, args.with_user
    )
    return _report(rep, len(_targets(root, args.with_daily, args.with_user)), args.fix)


if __name__ == "__main__":
    sys.exit(main())
