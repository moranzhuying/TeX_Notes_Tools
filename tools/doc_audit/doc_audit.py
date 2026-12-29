#!/usr/bin/env python3
"""doc_audit.py — 文档层体检。

把 2026-11-27 文档整理时用的判据固化成可重复运行的检查。十五项：

1. `spec_copy` `项目规范.md` 与 `.workbuddy/refs/REF-spec.md`
   是否同一份（sha256）。
2. `limits` `MEMORY.md` ≤ 4000 字符、项目 `AGENTS.md` ≤ 8000
   字符（注入上限）。
3. `sty` `preamble/` 样式组件同源组（主组 12 份 = 11 本笔记 +
   Math-Note；其余模板分叉）。
4. `coverage` README / CHANGELOG / Source / GLOSSARY /
   `<缩写>_Content.md` 是否每本齐全。
                 规范只写「必备」，不写计数，所以这里不比数字，
                 只报缺哪本。
5. `catalog` 每份 `*_Content.md` 里的 TeX 路径是否存在，条目数是否对得上
   Materials 台账。
6. `dangling` 活文档里被反引号引用的 `checkpoint-*.md` / `REF-*.md` /
   相对路径文件是否存在。
7. `lag`         `CHANGELOG.md` 落后最后一次提交的天数（> 30 天报警）。
8. `record_fields` 每份 `Materials/**/record.md` 的 `待核对问题`、
   `证明位置与待补事项` 是否取规范词表。
9. `checkpoints` `.workbuddy/checkpoints/*.md` 是否七节齐全、≤100 行、
   抬头元信息合规。
10. `readme_order` 11 本笔记 README 六节序与 Exam 八门课程 README
    四节序是否合规。
11. `template_docs` 五套 LaTeX 模板的现行链接、入口、命令和文档格式。
12. `encoding` 活文档与工具脚本是否为 UTF-8 无 BOM、LF。
13. `naming` 两级 `.workbuddy` 的 REF、检查点、工具脚本与用户级 refs 命名。
14. `report_style` `outputs/` 审计、复核等报告的体例：H1 后元信息、
    必备节与标准节序、审计报告发现与处置五列表头。
15. `agents_commands` `AGENTS.md` 常用命令表：脚本路径存在、裸
    `commit.py` 覆盖各笔记仓库、选项与预期标记可核。

口径（来自本仓库三次修检查器的教训）：
  · 排除 `backup/`、`_archive/`、`testbed/`、`cache/`、`tmp/`；
  · `checkpoint-*.md` 在 `.workbuddy/` 顶层，`REF-*.md` 在
  `.workbuddy/refs/` 与 `~/.workbuddy/refs/`；
  · 仓库内 `README.md` / `CHANGELOG.md` / `Source.md` / `GLOSSARY.md`
  一并纳入；
  · 计数按唯一的（来源文件，目标名）对，不按行；每日日志
  `.workbuddy/memory/*.md` 不扫，
    它是历史记录，引用随文件删除而失效属预期，回溯靠
    `REF-checkpoint-rename.md` 对照表；
  · `REF-checkpoint-rename.md` 与含「替代 / 并入 / 合并 / 已删 / 旧名 /
  改名 / 归档」的句子豁免。

用法：
    python -X utf8 WorkingTools/tools/doc_audit/doc_audit.py            # 全量体检
    python -X utf8 WorkingTools/tools/doc_audit/doc_audit.py --self-test # 先验证本脚本能抓错
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from template_docs import Audit as TemplateDocsAudit
from template_docs import build_fixture as build_template_docs_fixture

_SKIP = ("backup", "_archive", "testbed", "cache", "tmp")
_LIMITS = {"MEMORY.md": 4000, "AGENTS.md": 8000}
_LAG_WARN = 30
_EXEMPT_WORDS = (
    "替代",
    "并入",
    "合并",
    "已删",
    "旧名",
    "改名",
    "归档",
    "不是",
    "旧版",
    "不存在",
)
_CHECKPOINT_SECTIONS = [
    "目标",
    "状态",
    "验证",
    "决定与约束",
    "阻塞与未知",
    "关键文件",
    "下一步",
]
_BOOK_README_SECTIONS = ["简介", "构建与提交", "项目结构", "文档", "说明与限制", "变更记录"]
_EXAM_README_SECTIONS = ["考试信息", "材料", "文件结构", "关联"]
_PENDING_OK = ("未检查", "无")
_PENDING_PREFIX = ("待核对：", "已裁决：")
_PROOF_OK = ("未检查", "（无）", "已复核")
_PROOF_PREFIX = ("待补：", "已回填：")
_REPORT_TITLE = re.compile(r"^# .*(审计报告|复核报告|复验报告|推广结果报告)")
_REPORT_SKIP_DIRS = {"skill-comparison", "书签方案"}
_REPORT_REQUIRED = ("摘要", "范围与方法", "发现与处置", "验证与结论", "证据索引")
_REPORT_ORDER = (
    "摘要",
    "范围与方法",
    "风险分级",
    "发现与处置",
    "解决方案",
    "验证与结论",
    "证据索引",
)
_REPORT_TABLE = ["编号", "级别", "发现与证据", "处置与验收", "状态"]
_CMD_HEADER = ["用途", "命令", "预期"]
_PY_FLAGS = {
    "-X",
    "-B",
    "-E",
    "-I",
    "-O",
    "-OO",
    "-u",
    "-v",
    "-W",
    "-q",
    "-b",
    "-d",
    "-i",
    "-P",
    "-s",
    "-S",
}


class _Report:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []

    def add(self, level: str, code: str, msg: str) -> None:
        self.rows.append((level, code, msg))

    def fails(self) -> list[tuple[str, str, str]]:
        return [row for row in self.rows if row[0] == "FAIL"]

    def dump(self) -> None:
        width = max(len(item) for _, item, _ in self.rows) if self.rows else 8
        for level, code, msg in self.rows:
            print(f"  [{level}] {code.ljust(width)}  {msg}")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _books(root: Path) -> list[Path]:
    """`Learning/LaTeXNotes/` 下的笔记仓库。

    判据是「有 Materials 或 Content」**且**「在自己仓库根上是 git
    仓库」：
    `Learning/LaTeXNotes/` 下除十一本笔记外还放着模板的可运行副本（
    `Old_Note_Copy` 是
    Math-Article-Writing-Template 的副本，有 Content 但无 Materials、无
    `.git`），
    它不是笔记，算进分母会让规范 2.1 的覆盖检查永远对不上。
    """
    notes = root / "Learning/LaTeXNotes"
    out = []
    for path in sorted(notes.iterdir()):
        if not path.is_dir():
            continue
        if not ((path / "Content").is_dir() or (path / "Materials").is_dir()):
            continue
        if not (path / ".git").exists():
            continue
        out.append(path)
    return out


# 1 规范副本
def _check_spec_copy(root: Path, rep: _Report) -> None:
    path, item = root / "项目规范.md", root / ".workbuddy/refs/REF-spec.md"
    if not path.is_file() or not item.is_file():
        rep.add("FAIL", "spec_copy", f"缺文件：{path.name} 或 REF-spec.md")
        return
    same = _sha(path) == _sha(item)
    rep.add(
        "PASS" if same else "FAIL",
        "spec_copy",
        f"sha256 前 8 位 {_sha(path)[:8]} / {_sha(item)[:8]}；改完规范须跑 spec_sync --sync",
    )


# 2 字符上限
def _check_limits(root: Path, rep: _Report) -> None:
    for name, cap in _LIMITS.items():
        path = (
            (root / ".workbuddy/memory" / name)
            if name == "MEMORY.md"
            else (root / name)
        )
        if not path.is_file():
            rep.add("FAIL", "limits", f"缺 {path.relative_to(root)}")
            continue
        count = len(path.read_text(encoding="utf-8"))
        rep.add(
            "PASS" if count <= cap else "FAIL",
            "limits",
            f"{path.relative_to(root).as_posix()} {count} 字符 / 上限 {cap}",
        )


# 3 preamble 分组
#: `preamble/` 全量同步只适用于「十一本数学笔记 +
#: Learning/LaTeXTemplate/Math-Note」共 12 份。
#: Beamer、Math-Article-Writing 及其副本 `Old_Note_Copy` 是分叉版本，
#: 不参与同步，
#: 所以这里按「同源主组是否恰好覆盖笔记集 + Math-Note」判，
#: 不写死总份数——
#: 新增模板副本不该让检查失败。


def _preamble_sha(path: Path) -> str:
    """递归比对各组件的相对路径和文件内容。"""
    files = sorted(
        (path.relative_to(path).as_posix(), _sha(path))
        for path in path.rglob("*")
        if path.is_file()
    )
    raw = "\0".join(f"{name}:{digest}" for name, digest in files)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _check_sty(root: Path, rep: _Report) -> None:
    """只比笔记仓库与 Template 下的家族样式组件；outputs
    里的历史副本不算。
    """
    groups: dict[str, list[str]] = {}
    cands = list((root / "Learning/LaTeXNotes").glob("*/preamble")) + list(
        (root / "Learning/LaTeXTemplate").glob("*/preamble")
    )
    for candidate in cands:
        if not candidate.is_dir():
            continue
        rel = candidate.relative_to(root).as_posix()
        if any(item in rel for item in _SKIP):
            continue
        groups.setdefault(_preamble_sha(candidate)[:12], []).append(rel)
    total = sum(len(value) for value in groups.values())
    major_h, major_v = max(groups.items(), key=lambda kv: len(kv[1]), default=("", []))
    major = len(major_v)

    # 主组应当恰是：笔记集（有 Materials 的笔记）+
    # Learning/LaTeXTemplate/Math-Note
    want = {f"Learning/LaTeXNotes/{book.name}/preamble" for book in _books(root)}
    want.add("Learning/LaTeXTemplate/Math-Note/preamble")
    got = set(major_v)
    extra, missing = sorted(got - want), sorted(want - got)
    ok = extra == [] and missing == []
    detail = "；".join(
        f"{item}({len(value)})"
        for item, value in sorted(groups.items(), key=lambda kv: -len(kv[1]))
    )
    msg = f"共 {total} 组，最大同源组 {major} 份（{major_h[:8]}）"
    if ok:
        msg += f"；主组与「笔记 {len(want) - 1} 本 + Math-Note」完全一致"
    else:
        if extra:
            msg += f"；主组多出 {extra}"
        if missing:
            msg += f"；主组缺少 {missing}"
    rep.add("PASS" if ok else "FAIL", "sty", f"{msg}：{detail}")


# 4 覆盖数
def _check_coverage(root: Path, rep: _Report) -> None:
    """五项必备文件在每本笔记都要有。

    不比对数字：规范只写「必备」，计数会变，写进规范必然漂移。
    """
    bs = _books(root)
    checks = [
        ("README.md", lambda value: (value / "README.md").is_file()),
        ("CHANGELOG.md", lambda value: (value / "CHANGELOG.md").is_file()),
        ("Source.md", lambda value: (value / "Source.md").is_file()),
        ("GLOSSARY.md", lambda value: (value / "GLOSSARY.md").is_file()),
        ("<缩写>_Content.md", lambda path: bool(list(path.glob("*_Content.md")))),
    ]
    bad = []
    for label, ok in checks:
        lack = [path.name for path in bs if not ok(path)]
        if lack:
            bad.append(f"{label} 缺 {len(lack)} 本（{'、'.join(lack[:3])}）")
    rep.add(
        "PASS" if not bad else "FAIL",
        "coverage",
        f"{len(bs)} 本笔记，五项必备" + ("齐全" if not bad else "：" + "；".join(bad)),
    )


# 5 目录清单
_TEX_IN_CAT = re.compile(r"(Content/[^\s`；;）)]+\.tex)")


def _check_catalog(root: Path, rep: _Report) -> None:
    for book in _books(root):
        for cat in sorted(book.glob("*_Content.md")):
            text = cat.read_text(encoding="utf-8")
            # 兼容两种体例：`TeX \`path\`` 与「（path；链启用：
            # False）」；台账字段可能一条列两路径
            texs = [match.group(1) for match in _TEX_IN_CAT.finditer(text)]
            n_fields = len(re.findall(r"TeX `", text)) or len(texs)
            bad = [tex for tex in texs if not (book / tex).is_file()]
            led = (
                list((book / "Materials").glob("C*/[SA]*/N*/record.md"))
                + list((book / "Materials").glob("C*/N*/record.md"))
                + list((book / "Materials").glob("C*/[SA]*/record.md"))
                + list((book / "Materials").glob("A*/record.md"))
            )
            leaves = [
                path.relative_to(book).as_posix()
                for path in (book / "Content").rglob("*.tex")
                if path.name not in ("index.tex", "intro.tex")
                and "Summary" not in path.parts
            ]
            seen = set(texs)
            unbound = [leave for leave in leaves if leave not in seen]
            ok = bool(texs) and not bad and not unbound
            rep.add(
                "PASS" if ok else "FAIL",
                "catalog",
                f"{book.name}/{cat.name} 条目 {n_fields}、台账 {len(led)}、"
                f"失效路径 {len(bad)}、未入清单的正文 {len(unbound)}"
                + (f"，例 {bad[0]}" if bad else "")
                + (f"，例 {unbound[0]}" if unbound else ""),
            )
            if n_fields != len(led):
                rep.add(
                    "WARN",
                    "catalog",
                    f"{book.name} 条目与台账条数不等（{n_fields} vs {len(led)}）",
                )


# 6 悬空引用
_REF_PAT = re.compile(r"`((?:checkpoint-|REF-)[^`\s]+?\.md)`")
_REL_PAT = re.compile(
    r"`((?:\.workbuddy|Learning|School|Work|WorkingTools|outputs)/[^`\s]+?\.(?:md|py))`"
)


def _scope_files(root: Path) -> list[Path]:
    pats = [
        "项目规范.md",
        "AGENTS.md",
        ".workbuddy/*.md",
        ".workbuddy/refs/*.md",
        "Learning/LaTeXNotes/*/README.md",
        "Learning/LaTeXNotes/*/CHANGELOG.md",
        "Learning/LaTeXNotes/*/Source.md",
        "Learning/LaTeXNotes/*/GLOSSARY.md",
        "Learning/LaTeXNotes/*/*_Content.md",
    ]
    out: list[Path] = []
    for pat in pats:
        out += [path for path in root.glob(pat) if path.is_file()]
    return sorted(set(out))


_RENAME_ROW = re.compile(r"^\|\s*`([^`]+\.md)`\s*\|\s*`([^`]+\.md)`\s*\|")


def _rename_map(root: Path) -> dict[str, str]:
    """旧名 → 现名；REF-checkpoint-rename.md 是旧档名唯一的对照来源。"""
    path = root / ".workbuddy/refs/REF-checkpoint-rename.md"
    if not path.is_file():
        return {}
    out = {}
    for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = _RENAME_ROW.match(ln.strip())
        if match:
            out[match.group(1)] = match.group(2)
    return out


def resolve(root: Path, name: str, renames: dict[str, str] | None = None) -> bool:
    if name.startswith("checkpoint-"):
        if (root / ".workbuddy" / name).is_file():
            return True
        new = (renames or {}).get(name)
        return bool(new) and (root / ".workbuddy" / new).is_file()
    if name.startswith("REF-"):
        return (root / ".workbuddy/refs" / name).is_file() or (
            Path(os.path.expanduser("~/.workbuddy/refs")) / name
        ).is_file()
    if (root / name).is_file():
        return True
    if name.startswith(".workbuddy/"):
        base = name.split("/", 1)[1]
        new = (renames or {}).get(base)
        return bool(new) and (root / ".workbuddy" / new).is_file()
    return False


def _is_placeholder(name: str) -> bool:
    """`Learning/LaTeXNotes/<Book>/GLOSSARY.md`、`{a,b}.py`、
    `YYYY-MM-DD.md` 这类是写法示例。

    只按**路径本身**判，不看整行：一行里同时出现 `<Book>`
    占位符和一个真实脚本路径时，
    脚本路径仍要检查——否则
    `cmd --book <Book> ... .workbuddy/tools/已删脚本.py`
    会被整行豁免，过时命令就这么藏过去。
    """
    return any(ch in name for ch in "<>{}*") or "YYYY" in name


def _check_dangling(root: Path, rep: _Report) -> None:
    files = _scope_files(root)
    pairs: set[tuple[str, str]] = set()
    for file in files:
        if file.name == "REF-checkpoint-rename.md":
            continue
        for ln in file.read_text(encoding="utf-8", errors="replace").splitlines():
            if any(item in ln for item in _EXEMPT_WORDS):
                continue
            for pat in (_REF_PAT, _REL_PAT):
                for match in pat.finditer(ln):
                    if not _is_placeholder(match.group(1)):
                        pairs.add((file.relative_to(root).as_posix(), match.group(1)))
    renames = _rename_map(root)
    bad = sorted(pair for pair in pairs if not resolve(root, pair[1], renames))
    scanned = len(files)
    if scanned == 0:
        rep.add("FAIL", "dangling", "没有扫到任何文档，口径失效")
        return
    rep.add(
        "PASS" if not bad else "FAIL",
        "dangling",
        f"扫描 {scanned} 份、引用对 {len(pairs)} 个、失效 {len(bad)}"
        + (
            ""
            if not bad
            else "：" + "；".join(f"{item}→{text}" for item, text in bad[:4])
        ),
    )


# 7 CHANGELOG 滞后
def _last_commit(repo: Path) -> int | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(repo), "log", "-1", "--format=%ct"],
            capture_output=True,
            text=True,
            timeout=20,
        )
        return (
            int(out.stdout.strip())
            if out.returncode == 0 and out.stdout.strip()
            else None
        )
    except Exception:  # noqa: BLE001
        return None


def _check_lag(root: Path, rep: _Report) -> None:
    rows = []
    for book in _books(root):
        cl = book / "CHANGELOG.md"
        if not (cl.is_file() and (book / ".git").exists()):
            continue
        ts = _last_commit(book)
        if ts is None:
            continue
        days = (cl.stat().st_mtime - ts) / 86400
        rows.append((book.name, days))
        if days > _LAG_WARN:
            rep.add(
                "WARN",
                "lag",
                f"{book.name} CHANGELOG 落后 {days:.0f} 天（阈值 {_LAG_WARN}）",
            )
    if not rows:
        rep.add("FAIL", "lag", "没有可比的仓库")
        return
    worst = max(rows, key=lambda record: record[1])
    rep.add(
        "PASS",
        "lag",
        f"比对 {len(rows)} 个仓库，最大滞后 {worst[1]:.0f} 天（{worst[0]}）",
    )


# 8 record.md 状态词表
def _check_record_fields(root: Path, rep: _Report) -> None:
    pat_pending = re.compile(r"^- 待核对问题：\s*(.*)$", re.M)
    pat_proof = re.compile(r"^- 证明位置与待补事项：\s*(.*)$", re.M)
    records = sorted((root / "Learning/LaTeXNotes").glob("*/Materials/**/record.md"))
    bad = []
    for record in records:
        text = record.read_text(encoding="utf-8", errors="replace")
        for field, pat, exact, prefix in (
            ("待核对问题", pat_pending, _PENDING_OK, _PENDING_PREFIX),
            ("证明位置与待补事项", pat_proof, _PROOF_OK, _PROOF_PREFIX),
        ):
            match = pat.search(text)
            if not match:
                bad.append(f"{record.relative_to(root).as_posix()} 缺 {field}")
                continue
            value = match.group(1).strip()
            if value not in exact and not value.startswith(prefix):
                bad.append(
                    f"{record.relative_to(root).as_posix()} {field}={value[:30]}"
                )
    if not records:
        rep.add("PASS", "record_fields", "没有 record.md，跳过")
        return
    rep.add(
        "PASS" if not bad else "FAIL",
        "record_fields",
        f"扫描 {len(records)} 份 record.md，违规 {len(bad)}"
        + ("" if not bad else "：" + "；".join(bad[:3])),
    )


# 9 检查点格式
def _check_checkpoints(root: Path, rep: _Report) -> None:
    files = sorted((root / ".workbuddy/checkpoints").glob("*.md"))
    if not files:
        rep.add("PASS", "checkpoints", "没有检查点，跳过")
        return
    bad = []
    for file in files:
        lines = file.read_text(encoding="utf-8", errors="replace").splitlines()
        if len(lines) > 100:
            bad.append(f"{file.name} 行数 {len(lines)}>100")
        meta = next((line for line in lines[:5] if line.startswith("> 更新：")), "")
        if not meta or "｜ 状态：" not in meta:
            bad.append(f"{file.name} 缺抬头元信息")
        heads = [line[3:].strip() for line in lines if line.startswith("## ")]
        if heads != _CHECKPOINT_SECTIONS:
            bad.append(f"{file.name} 七节不全或序错")
    rep.add(
        "PASS" if not bad else "FAIL",
        "checkpoints",
        f"扫描 {len(files)} 份检查点，合规 {'是' if not bad else '否'}"
        + ("" if not bad else "：" + "；".join(bad[:3])),
    )


# 10 README 节序
def _h2(path: Path) -> list[str]:
    return [
        line[3:].strip()
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines()
        if line.startswith("## ")
    ]


def _check_readme_order(root: Path, rep: _Report) -> None:
    bad = []
    value = 0
    for book in _books(root):
        path = book / "README.md"
        if not path.is_file():
            continue
        value += 1
        hs = _h2(path)
        got = [item for item in hs if item in _BOOK_README_SECTIONS]
        if got != _BOOK_README_SECTIONS:
            bad.append(f"{book.name}/README.md 节序 {got}")
    exam = root / "School/Exam"
    if exam.is_dir():
        for item in sorted(exam.iterdir()):
            path = item / "README.md"
            if not path.is_file():
                continue
            hs = _h2(path)
            if "考试信息" not in hs:
                continue
            value += 1
            got = [item for item in hs if item in _EXAM_README_SECTIONS]
            if got != _EXAM_README_SECTIONS:
                bad.append(f"School/Exam/{item.name}/README.md 节序 {got}")
    rep.add(
        "PASS" if not bad else "FAIL",
        "readme_order",
        f"扫描 {value} 份 README，节序违规 {len(bad)}"
        + ("" if not bad else "：" + "；".join(bad[:3])),
    )


# 自检
def _build_fixture(root: Path) -> None:
    (root / ".workbuddy/refs").mkdir(parents=True)
    (root / ".workbuddy/memory").mkdir(parents=True)
    spec = "\n".join(
        [
            "| `README.md` | **静态** | 说明 | 10/10 |",
            "| `CHANGELOG.md` | **动态** | 见 §3.1 | 10/10 |",
            "| `Source.md` | **静态** | 来源 | 10/10 |",
            "| `GLOSSARY.md` | 动态 | 术语 | 10/10 |",
            "| `<缩写>_Content.md` | 静态 | 目录清单 | 10/10 |",
        ]
    )
    (root / "项目规范.md").write_bytes(spec.encode("utf-8"))
    (root / ".workbuddy/refs/REF-spec.md").write_bytes(spec.encode("utf-8"))
    (root / ".workbuddy/memory/MEMORY.md").write_text("短记忆", encoding="utf-8")
    (root / "AGENTS.md").write_text(
        "# fixture\n\n## 常用命令\n\n"
        "| 用途 | 命令 | 预期 |\n"
        "|---|---|---|\n"
        "| 工具 | `python -X utf8 WorkingTools/tools/demo/demo.py --alpha` "
        "| 输出 `结论：通过` |\n"
        "| 提交 | `python -X utf8 commit.py -y` | 不合规直接拒绝 |\n\n"
        "## 硬规则\n\n- 无\n",
        encoding="utf-8",
        newline="",
    )
    (root / "WorkingTools/tools/demo").mkdir(parents=True, exist_ok=True)
    (root / "WorkingTools/tools/demo/demo.py").write_text(
        '"""fixture 工具：--alpha 输出 结论：通过。"""\n',
        encoding="utf-8",
        newline="",
    )
    (root / "outputs").mkdir(parents=True, exist_ok=True)
    (root / "outputs/fixture-audit.md").write_text(
        "# Fixture 审计报告\n\n"
        "> 日期：2026-01-01｜状态：已关闭｜对象：fixture\n\n"
        "## 摘要\n\nx\n\n## 范围与方法\n\nx\n\n"
        "## 发现与处置\n\n"
        "| 编号 | 级别 | 发现与证据 | 处置与验收 | 状态 |\n"
        "|---|---|---|---|---|\n"
        "| F01 | P2 | 例 | 改完 | 已关闭 |\n\n"
        "## 验证与结论\n\nx\n\n## 证据索引\n\n- 本文件\n",
        encoding="utf-8",
        newline="",
    )
    (root / "outputs/fixture-review.md").write_text(
        "# Fixture 独立复核报告\n\n"
        "> 日期：2026-01-01｜状态：已关闭\n\n"
        "## 摘要\n\nx\n\n## 范围与方法\n\nx\n\n"
        "## 发现与处置\n\n"
        "| 编号 | 结论 | 依据 |\n"
        "|---|---|---|\n"
        "| R01 | 通过 | 例 |\n\n"
        "## 验证与结论\n\nx\n\n## 证据索引\n\n- 本文件\n",
        encoding="utf-8",
        newline="",
    )

    # 十一本笔记（有 Materials、有 .git），各一份同源
    # preamble/macros.tex
    notes = []
    for i in range(10):
        path = root / f"Learning/LaTeXNotes/B{i:02d}"
        (path / "Materials/C01/S01/N01").mkdir(parents=True)
        (path / "Content/C01/S01").mkdir(parents=True)
        (path / "Content/C01/S01/one.tex").write_text("x", encoding="utf-8")
        (path / "Materials/C01/S01/N01/record.md").write_text(
            "- TeX：Content/C01/S01/one.tex\n- 证明位置与待补事项：未检查\n"
            "- 待核对问题：未检查\n",
            encoding="utf-8",
        )
        for name in ("CHANGELOG.md", "Source.md", "GLOSSARY.md"):
            (path / name).write_text(f"# {name}\n", encoding="utf-8")
        (path / "README.md").write_text(
            "# README\n\n## 简介\nx\n\n## 构建与提交\nx\n\n## 项目结构\nx\n\n"
            "## 文档\nx\n\n## 说明与限制\nx\n\n## 变更记录\nx\n",
            encoding="utf-8",
        )
        (path / "A_Content.md").write_text(
            "# 台账\n\n- C01/S01/N01：one；TeX `Content/C01/S01/one.tex`；"
            "Materials/C01/S01/N01\n",
            encoding="utf-8",
        )
        (path / "preamble").mkdir()
        (path / "preamble" / "macros.tex").write_text("same", encoding="utf-8")
        subprocess.run(["git", "-C", str(path), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(path), "add", "-A"], check=True)
        subprocess.run(
            [
                "git",
                "-C",
                str(path),
                "-c",
                "user.email=t@example.com",
                "-c",
                "user.name=fixture",
                "commit",
                "-qm",
                "init",
            ],
            check=True,
        )
        (path / "commit.py").write_text(
            '"""fixture commit：-y --path --no-lint。"""\n',
            encoding="utf-8",
            newline="",
        )
        notes.append(path)
    # 模板：Math-Note 与笔记同源；Beamer / Article 是分叉版
    (root / "Learning/LaTeXTemplate/Math-Note/preamble").mkdir(parents=True)
    (root / "Learning/LaTeXTemplate/Math-Note/preamble/macros.tex").write_text(
        "same", encoding="utf-8"
    )
    for preamble in (
        *sorted((root / "Learning/LaTeXNotes").glob("*/preamble")),
        root / "Learning/LaTeXTemplate/Math-Note/preamble",
    ):
        nested = preamble / "layout"
        nested.mkdir()
        (nested / "headings.tex").write_text("common headings", encoding="utf-8")
    for name in ("Learning/LaTeXTemplate/Beamer", "Learning/LaTeXTemplate/Article"):
        data = root / name
        (data / "preamble").mkdir(parents=True)
        (data / "preamble/macros.tex").write_text("fork-" + name, encoding="utf-8")
    # 非笔记目录：模板副本，有 Content 但没有 Materials、不是 git 仓库
    copy = root / "Learning/LaTeXNotes/Old_Note_Copy"
    copy.mkdir(parents=True)
    (copy / "Content").mkdir()
    (copy / "preamble").mkdir()
    (copy / "preamble/macros.tex").write_text("fork-article", encoding="utf-8")
    # 检查点与 Exam 课程 README：供格式与节序检查
    (root / ".workbuddy/checkpoints").mkdir(parents=True, exist_ok=True)
    (root / ".workbuddy/checkpoints/checkpoint-fixture.md").write_bytes(
        (
            "# 检查点：fixture\n\n> 更新：2026-01-01 00:00 ｜ 状态：进行中 ｜ 仓库：fixture\n\n"
            + "\n\n".join(f"## {item}\n\nx" for item in _CHECKPOINT_SECTIONS)
            + "\n"
        ).encode("utf-8")
    )
    ex = root / "School/Exam/Course"
    ex.mkdir(parents=True)
    (ex / "README.md").write_text(
        "# Course\n\n## 考试信息\nx\n\n## 材料\nx\n\n## 文件结构\nx\n\n## 关联\nx\n",
        encoding="utf-8",
    )
    return notes


_EOL_SKIP_PARTS = {"__pycache__", "_data", "cache", "backup", "tmp", "outputs"}
_NAME_REF = re.compile(r"REF-[a-z0-9]+(?:-[a-z0-9]+)*\.md")
_NAME_CHECKPOINT = re.compile(r"checkpoint-[a-z0-9]+(?:-[a-z0-9]+)*\.md")
_NAME_KEBAB = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\.md")
_NAME_SNAKE_PY = re.compile(r"[a-z0-9_]+\.py")
_NAME_TOOL_DIR = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def _active_text_files(root: Path) -> list[Path]:
    files = [
        root / name
        for name in ("AGENTS.md", "README.md", "项目规范.md")
        if (root / name).is_file()
    ]
    for sub in (
        ".workbuddy/refs",
        ".workbuddy/checkpoints",
        ".workbuddy/memory",
        ".workbuddy/prompts",
        ".workbuddy/tools",
        "WorkingTools/tools",
        "WorkingTools/src",
    ):
        base = root / sub
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file() or any(
                part in _EOL_SKIP_PARTS for part in path.parts
            ):
                continue
            if path.suffix.lower() in (".md", ".py", ".json", ".txt", ".bat", ".cmd"):
                files.append(path)
    return files


def _check_encoding(root: Path, rep: _Report) -> None:
    files = _active_text_files(root)
    bad: list[str] = []
    for path in files:
        try:
            data = path.read_bytes()
        except OSError:
            continue
        rel = path.relative_to(root)
        if path.suffix.lower() == ".bat":
            bare_lf = b"\n" in data.replace(b"\r\n", b"")
            if not data.isascii() or b"\r\n" not in data or bare_lf:
                bad.append(f"{rel}（.bat 需 ASCII 与 CRLF）")
            continue
        if path.suffix.lower() == ".cmd":
            if not data.isascii() or b"\r\n" in data:
                bad.append(f"{rel}（.cmd 需 ASCII 与 LF）")
            continue
        if data.startswith(b"\xef\xbb\xbf"):
            bad.append(f"{rel}（BOM）")
        elif b"\r\n" in data:
            bad.append(f"{rel}（CRLF）")
        elif b"\r" in data:
            bad.append(f"{rel}（CR）")
    if bad:
        rep.add("FAIL", "encoding", f"编码或换行违规 {len(bad)} 个：" + "；".join(bad[:6]))
    else:
        rep.add("PASS", "encoding", f"扫描 {len(files)} 个文件，UTF-8 无 BOM、LF")


def _check_naming(root: Path, rep: _Report) -> None:
    bad: list[str] = []
    refs = root / ".workbuddy/refs"
    if refs.is_dir():
        for path in sorted(refs.glob("*.md")):
            if not _NAME_REF.fullmatch(path.name):
                bad.append(f"refs/{path.name}")
    checkpoints = root / ".workbuddy/checkpoints"
    if checkpoints.is_dir():
        for path in sorted(checkpoints.glob("*.md")):
            if not _NAME_CHECKPOINT.fullmatch(path.name):
                bad.append(f"checkpoints/{path.name}")
    tools = root / ".workbuddy/tools"
    if tools.is_dir():
        for path in sorted(tools.rglob("*")):
            if "__pycache__" in path.parts:
                continue
            if path.is_dir() and path.parent == tools:
                if not _NAME_TOOL_DIR.fullmatch(path.name):
                    bad.append(f"tools/{path.name}/")
            elif path.is_file() and path.suffix == ".py":
                if not _NAME_SNAKE_PY.fullmatch(path.name):
                    bad.append(f"tools/{path.relative_to(tools)}")
    user_refs = Path.home() / ".workbuddy" / "refs"
    if user_refs.is_dir():
        for path in sorted(user_refs.iterdir()):
            if not path.is_file():
                continue
            if path.suffix == ".md" and not _NAME_KEBAB.fullmatch(path.name):
                bad.append(f"~/.workbuddy/refs/{path.name}")
            elif path.suffix == ".py" and not _NAME_SNAKE_PY.fullmatch(path.name):
                bad.append(f"~/.workbuddy/refs/{path.name}")
    if bad:
        rep.add("FAIL", "naming", f"命名违规 {len(bad)} 个：" + "；".join(bad[:6]))
    else:
        rep.add("PASS", "naming", "两级 .workbuddy 的 REF、检查点、工具脚本与用户级 refs 命名合规")


def _check_template_docs(root: Path, rep: _Report) -> None:
    TemplateDocsAudit(
        root,
        rep.add,
        {
            "待核对问题": (_PENDING_OK, _PENDING_PREFIX),
            "证明位置与待补事项": (_PROOF_OK, _PROOF_PREFIX),
        },
    ).run()


# 14 报告体例抽检
def _report_files(root: Path) -> list[Path]:
    base = root / "outputs"
    if not base.is_dir():
        return []
    out = []
    for path in sorted(base.rglob("*.md")):
        parents = path.relative_to(base).parts[:-1]
        if any(
            part in _REPORT_SKIP_DIRS or part.startswith("workbench_")
            for part in parents
        ):
            continue
        out.append(path)
    return out


def _has_report_table(lines: list[str]) -> bool:
    in_section = False
    for line in lines:
        if line.startswith("## "):
            in_section = line[3:].strip() == "发现与处置"
            continue
        if not in_section or not line.strip().startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells == _REPORT_TABLE:
            return True
    return False


def _check_report_style(root: Path, rep: _Report) -> None:
    bad: list[str] = []
    count = 0
    for path in _report_files(root):
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        h1 = next(
            (i for i, line in enumerate(lines) if line.startswith("# ")), None
        )
        if h1 is None:
            continue
        title = lines[h1]
        if not _REPORT_TITLE.search(title) or "历史" in title:
            continue
        count += 1
        rel = path.relative_to(root).as_posix()
        meta = "\n".join(
            line for line in lines[h1 + 1 : h1 + 7] if line.startswith(">")
        )
        if not meta or "日期" not in meta or "状态" not in meta:
            bad.append(f"{rel} 缺少 H1 后元信息或日期/状态")
        h2 = [line[3:].strip() for line in lines if line.startswith("## ")]
        missing = [item for item in _REPORT_REQUIRED if item not in h2]
        if missing:
            bad.append(f"{rel} 缺少必备节 {'、'.join(missing)}")
        present = [item for item in _REPORT_ORDER if item in h2]
        positions = [h2.index(item) for item in present]
        if positions != sorted(positions):
            bad.append(f"{rel} 标准节序错误")
        if "审计报告" in title and "复核报告" not in title:
            if not _has_report_table(lines):
                bad.append(f"{rel} 发现与处置缺少五列表头")
    if count == 0:
        rep.add("PASS", "report_style", "没有匹配的审计/复核报告，跳过")
        return
    rep.add(
        "PASS" if not bad else "FAIL",
        "report_style",
        f"扫描 {count} 份报告，体例违规 {len(bad)}"
        + ("" if not bad else "：" + "；".join(bad[:3])),
    )


# 15 AGENTS 常用命令预期
def _table_cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _parse_agents_commands(
    text: str,
) -> tuple[list[tuple[str, str]] | None, str]:
    lines = text.splitlines()
    start = next(
        (i for i, line in enumerate(lines) if line.strip() == "## 常用命令"),
        None,
    )
    if start is None:
        return None, ""
    rows: list[tuple[str, str]] = []
    header: list[str] | None = None
    for line in lines[start + 1 :]:
        if line.startswith("## "):
            break
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = _table_cells(stripped)
        if header is None:
            header = cells
            continue
        if all(set(cell) <= set("-: ") for cell in cells):
            continue
        if len(cells) >= 3:
            rows.append((cells[1], cells[2]))
    if header is None:
        return None, ""
    if header != _CMD_HEADER:
        return None, f"常用命令表头 {header} 应为 用途 | 命令 | 预期"
    return rows, ""


def _marker_needles(marker: str) -> list[str]:
    marker = marker.strip()
    if not marker or marker.startswith("-"):
        return []
    if not re.search(r"[\w\u4e00-\u9fff]", marker):
        return []
    if "<" in marker or ">" in marker:
        prefix = marker.split("<", 1)[0].split(">", 1)[0]
        return [prefix] if "/" in prefix else []
    return [part.strip() for part in re.split(r"[：:]", marker) if part.strip()]


def _check_agents_commands(root: Path, rep: _Report) -> None:
    path = root / "AGENTS.md"
    if not path.is_file():
        rep.add("PASS", "agents_commands", "AGENTS.md 缺失，跳过")
        return
    rows, problem = _parse_agents_commands(
        path.read_text(encoding="utf-8", errors="replace")
    )
    if problem:
        rep.add("FAIL", "agents_commands", problem)
        return
    if rows is None:
        rep.add("PASS", "agents_commands", "AGENTS.md 无常用命令表，跳过")
        return
    books = _books(root)
    bad: list[str] = []
    rel_paths = 0
    commit_checked = 0
    for index, (command, expected) in enumerate(rows, 1):
        tokens: set[str] = set()
        for match in re.finditer(
            r"(?:WorkingTools|\.workbuddy)/[^\s`<>\"']+", command
        ):
            tokens.add(match.group(0).rstrip("，。；;）)"))
        for match in re.finditer(
            r"[A-Za-z0-9_.\-/]+\.(?:py|sh|ps1|bat|cmd)", command
        ):
            tokens.add(match.group(0))
        scripts: list[Path] = []
        for token in sorted(tokens):
            if "/" in token:
                if ":" in token or token.startswith("/"):
                    continue
                rel_paths += 1
                rel_token = token[2:] if token.startswith("./") else token
                target = root / rel_token
                if target.is_file():
                    scripts.append(target)
                else:
                    bad.append(f"第 {index} 行路径 {token} 不存在")
            elif token == "commit.py":
                commit_checked = len(books)
                if not books:
                    bad.append("没有笔记仓库，无法核对 commit.py")
                for book in books:
                    target = book / "commit.py"
                    if target.is_file():
                        scripts.append(target)
                    else:
                        bad.append(f"{book.name}/commit.py 缺失")
            elif token.endswith((".py", ".sh", ".ps1", ".bat", ".cmd")):
                rel_paths += 1
                target = root / token
                if target.is_file():
                    scripts.append(target)
                else:
                    bad.append(f"第 {index} 行路径 {token} 不存在")
        sources = [
            script.read_text(encoding="utf-8", errors="replace")
            for script in scripts
        ]
        options = {
            item
            for item in re.findall(
                r"(?<![\w-])(--[a-z][a-z0-9-]*|-[A-Za-z])(?![\w-])",
                command + " " + expected,
            )
            if item not in _PY_FLAGS
        }
        for option in sorted(options):
            if scripts and not all(option in source for source in sources):
                names = "、".join(
                    script.relative_to(root).as_posix() for script in scripts[:3]
                )
                bad.append(f"第 {index} 行选项 {option} 未见于 {names}")
        evidence = list(sources)
        for script in scripts:
            for doc in sorted(script.parent.glob("*.md")):
                evidence.append(doc.read_text(encoding="utf-8", errors="replace"))
        if not scripts:
            for name in ("项目规范.md", ".workbuddy/refs/REF-latex.md"):
                doc = root / name
                if doc.is_file():
                    evidence.append(doc.read_text(encoding="utf-8", errors="replace"))
        corpus = "\n".join(evidence)
        for marker in re.findall(r"`([^`]+)`", expected):
            for needle in _marker_needles(marker):
                if needle not in corpus:
                    bad.append(f"第 {index} 行预期 `{marker}` 无依据")
    rep.add(
        "PASS" if not bad else "FAIL",
        "agents_commands",
        f"扫描 {len(rows)} 条命令、相对脚本 {rel_paths} 个、"
        f"commit.py {commit_checked} 份，违规 {len(bad)}"
        + ("" if not bad else "：" + "；".join(bad[:3])),
    )


def _run_all(root: Path) -> _Report:
    rep = _Report()
    _check_spec_copy(root, rep)
    _check_limits(root, rep)
    _check_sty(root, rep)
    _check_coverage(root, rep)
    _check_catalog(root, rep)
    _check_dangling(root, rep)
    _check_lag(root, rep)
    _check_record_fields(root, rep)
    _check_checkpoints(root, rep)
    _check_readme_order(root, rep)
    _check_template_docs(root, rep)
    _check_encoding(root, rep)
    _check_naming(root, rep)
    _check_report_style(root, rep)
    _check_agents_commands(root, rep)
    return rep


def _self_test() -> int:
    print("== 自检：构造干净仓应零 FAIL，再逐项注入错误应各自命中 ==")
    ok = True
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "ws"
        root.mkdir()
        _build_fixture(root)
        build_template_docs_fixture(root)
        clean = _run_all(root)
        if clean.fails():
            ok = False
            print("  干净仓出现 FAIL：")
            for item in clean.fails():
                print("   ", item)
        else:
            print("  干净仓：无 FAIL")

        def inject(name: str, mutator, expect: str, message: str = "") -> None:
            nonlocal ok
            with tempfile.TemporaryDirectory() as td2:
                r2 = Path(td2) / "ws"
                shutil.copytree(root, r2)
                mutator(r2)
                if expect == "template_docs":
                    rep = _Report()
                    _check_template_docs(r2, rep)
                else:
                    rep = _run_all(r2)
                hit = any(
                    item == expect and message in match
                    for _, item, match in rep.fails()
                )
                print(
                    f"  注入 {name}: {'命中' if hit else '未命中（失败）'} -> {expect}"
                )
                if not hit:
                    ok = False

        inject(
            "规范副本分叉",
            lambda record: (record / ".workbuddy/refs/REF-spec.md").write_text(
                "改过", encoding="utf-8"
            ),
            "spec_copy",
        )
        inject(
            "MEMORY 超限",
            lambda record: (record / ".workbuddy/memory/MEMORY.md").write_text(
                "长" * 5000, encoding="utf-8"
            ),
            "limits",
        )
        # 主组里混进分叉版本：把某一本笔记的 style 改成与多数不一致
        inject(
            "笔记 sty 掉队",
            lambda record: (
                record / "Learning/LaTeXNotes/B03/preamble/macros.tex"
            ).write_text("drifted", encoding="utf-8"),
            "sty",
        )
        inject(
            "递归样式组件掉队",
            lambda record: (
                record / "Learning/LaTeXNotes/B03/preamble/layout/headings.tex"
            ).write_text("drifted nested headings", encoding="utf-8"),
            "sty",
        )
        # 主组缺一份：Math-Note 被删，主组只剩笔记，不再覆盖 Math-Note
        inject(
            "Math-Note sty 缺失",
            lambda record: shutil.rmtree(
                record / "Learning/LaTeXTemplate/Math-Note/preamble"
            ),
            "sty",
        )
        inject(
            "README 缺失",
            lambda record: (record / "Learning/LaTeXNotes/B00/README.md").unlink(),
            "coverage",
        )
        # 非笔记目录（Old_Note_Copy）不该进分母：把它算进去会让 1/1 变 1/2
        inject(
            "非笔记目录被误算",
            lambda record: (record / "Learning/LaTeXNotes/Old_Note_Copy/.git").mkdir(),
            "coverage",
        )
        inject(
            "清单路径失效",
            lambda record: (record / "Learning/LaTeXNotes/B00/A_Content.md").write_text(
                "# 台账\n\n- C01/S01/N01：x；TeX `Content/none.tex`；Materials/C01/S01/N01\n",
                encoding="utf-8",
            ),
            "catalog",
        )
        inject(
            "悬空检查点引用",
            lambda record: (record / "Learning/LaTeXNotes/B00/README.md").write_text(
                "# README\n\n见 `checkpoint-not-exist.md`。\n", encoding="utf-8"
            ),
            "dangling",
        )
        inject(
            "新增未入库的正文",
            lambda record: (
                record / "Learning/LaTeXNotes/B00/Content/C01/S01/two.tex"
            ).write_text("y", encoding="utf-8"),
            "catalog",
        )
        inject(
            "record 状态词表越界",
            lambda record: (
                record / "Learning/LaTeXNotes/B00/Materials/C01/S01/N01/record.md"
            ).write_text(
                "- TeX：Content/C01/S01/one.tex\n- 证明位置与待补事项：未检查\n"
                "- 待核对问题：未检查中\n",
                encoding="utf-8",
            ),
            "record_fields",
        )
        inject(
            "检查点节数不全",
            lambda record: (
                record / ".workbuddy/checkpoints/checkpoint-bad.md"
            ).write_text(
                "# 检查点：bad\n\n> 更新：2026-01-01 00:00 ｜ 状态：进行中 ｜ 仓库：x\n\n## 目标\n\nx\n",
                encoding="utf-8",
            ),
            "checkpoints",
        )
        inject(
            "README 节序错",
            lambda record: (record / "School/Exam/Course/README.md").write_text(
                "# Course\n\n## 考试信息\nx\n\n## 文件结构\nx\n\n## 材料\nx\n\n## 关联\nx\n",
                encoding="utf-8",
            ),
            "readme_order",
        )

        def edit_template_doc(root, path, before, after):
            target = root / "Learning/LaTeXTemplate" / path
            current = target.read_text(encoding="utf-8")
            if before not in current:
                raise ValueError(f"自检夹具缺少待修改文字：{path}：{before}")
            target.write_text(
                current.replace(before, after, 1), encoding="utf-8", newline=""
            )

        cases = (
            (
                "现行文档断链",
                "Math-Note/README.md",
                "(config/metadata.tex)",
                "(config/deleted.tex)",
                "链接目标不存在",
            ),
            (
                "链接大小写不符",
                "Math-Note/README.md",
                "(config/metadata.tex)",
                "(config/Metadata.tex)",
                "链接目标不存在或大小写不符",
            ),
            (
                "标题锚点失效",
                "Math-Note/README.md",
                "#重复标题-1",
                "#重复标题-9",
                "找不到标题锚点",
            ),
            (
                "命令参数拼错",
                "Math-Note/README.md",
                "--dry-run",
                "--dry-run-typo",
                "无参数 --dry-run-typo",
            ),
            (
                "现行配置路径失效",
                "Math-Note/README.md",
                "# 模板",
                "# 模板\n\n`config/missing.tex`",
                "配置或入口文件不存在",
            ),
            (
                "文章旧宏包入口",
                "Math-Article-Writing/README.md",
                "# 模板",
                "# 模板\n\n`\\usepackage{./structure}`",
                "旧的 structure 导言区入口",
            ),
            (
                "笔记旧父级宏包路径",
                "Math-Note/README.md",
                "# 模板",
                "# 模板\n\n使用 `../structure`。",
                "旧的 structure 导言区入口",
            ),
            (
                "笔记旧样式文件",
                "Math-Note/README.md",
                "# 模板",
                "# 模板\n\n编辑 `structure.sty`。",
                "旧的 structure 导言区入口",
            ),
            (
                "缺少示意路径标注",
                "Math-Note/README.md",
                "先自行准备",
                "图源已经位于",
                "配置或入口文件不存在：figures/example.tex",
            ),
            (
                "跨目引用旧格式",
                "Math-Note/README.md",
                "# 模板",
                "# 模板\n\n第2章 §7 no.1 命题 3。",
                "旧的 no. 编号",
            ),
            (
                "课件作者旧入口",
                "Beamer-Presentation-Normal/README.md",
                "# 模板",
                "# 模板\n\n在 `main.tex` 修改作者。",
                "课件作者或单位应在",
            ),
            (
                "资料字段缺失",
                "Math-Note/Materials/C01/S01/N01/record.md",
                "- PDF 页序号：未检查\n",
                "",
                "缺少字段或填写值：PDF 页序号",
            ),
            (
                "字段状态越界",
                "Math-Note/Materials/C01/S01/N01/record.md",
                "待核对问题：未检查",
                "待核对问题：已检查",
                "状态不在词表",
            ),
            (
                "审核表头过时",
                "Math-Note/Materials/C01/S01/review.md",
                "目编号 | 标题",
                "编号 | 标题",
                "审核表头",
            ),
            (
                "审核表分隔列数不符",
                "Math-Note/Materials/C01/S01/review.md",
                "|" + "---|" * 10,
                "|" + "---|" * 11,
                "审核表头",
            ),
            (
                "术语状态与分区不符",
                "Math-Note/GLOSSARY.md",
                "## 二、待终审",
                "| test | test | 测试 | 待终审 | 示例 |\n\n## 二、待终审",
                "状态应为 已定",
            ),
            (
                "现代日志日期无效",
                "Exam-Workbook/CHANGELOG.md",
                "2026-01-01",
                "2026-02-31",
                "日期标题应为有效日期",
            ),
            (
                "现代日志分类不符",
                "Exam-Workbook/CHANGELOG.md",
                "### 修复",
                "### 杂项",
                "分类应位于日期下",
            ),
            (
                "历史记录之前的断链",
                "Exam-Workbook/CHANGELOG.md",
                "- 修复示例。",
                "- [现行路径](retired.md)",
                "链接目标不存在",
            ),
        )
        for name, path, before, after, message in cases:
            inject(
                name,
                lambda record, value=path, other=before, text=after: edit_template_doc(
                    record, value, other, text
                ),
                "template_docs",
                message,
            )

        inject(
            "文档带 CRLF",
            lambda record: (record / "AGENTS.md").write_bytes("规则\r\n".encode("utf-8")),
            "encoding",
        )
        inject(
            "检查点命名不合规",
            lambda record: (
                record / ".workbuddy/checkpoints/Check Point.md"
            ).write_text("# 检查点\n", encoding="utf-8"),
            "naming",
        )
        inject(
            "cmd 脚本非 ASCII",
            lambda record: (
                (record / ".workbuddy/tools").mkdir(parents=True, exist_ok=True),
                (record / ".workbuddy/tools/bad.cmd").write_bytes(
                    "echo 中文\r\n".encode("utf-8")
                ),
            ),
            "encoding",
        )
        inject(
            "bat 脚本带 LF",
            lambda record: (
                (record / ".workbuddy/tools").mkdir(parents=True, exist_ok=True),
                (record / ".workbuddy/tools/good.bat").write_bytes(b"@echo off\necho ok\n"),
            ),
            "encoding",
        )
        inject(
            "工具目录含下划线",
            lambda record: (
                (record / ".workbuddy/tools").mkdir(parents=True, exist_ok=True),
                (record / ".workbuddy/tools/Bad_Dir").mkdir(),
            ),
            "naming",
        )
        inject(
            "报告缺必备节",
            lambda record: (
                record / "outputs/fixture-audit.md"
            ).write_text(
                (record / "outputs/fixture-audit.md")
                .read_text(encoding="utf-8")
                .replace("## 证据索引\n\n- 本文件\n", ""),
                encoding="utf-8",
            ),
            "report_style",
        )
        inject(
            "报告标准节序错",
            lambda record: (
                record / "outputs/fixture-audit.md"
            ).write_text(
                (record / "outputs/fixture-audit.md")
                .read_text(encoding="utf-8")
                .replace(
                    "## 摘要\n\nx\n\n## 范围与方法",
                    "## 范围与方法\n\nx\n\n## 摘要",
                ),
                encoding="utf-8",
            ),
            "report_style",
        )
        inject(
            "审计报告缺五列表头",
            lambda record: (
                record / "outputs/fixture-audit.md"
            ).write_text(
                (record / "outputs/fixture-audit.md")
                .read_text(encoding="utf-8")
                .replace(
                    "| 编号 | 级别 | 发现与证据 | 处置与验收 | 状态 |",
                    "| 编号 | 级别 | 发现 | 处置 | 状态 |",
                ),
                encoding="utf-8",
            ),
            "report_style",
        )
        inject(
            "AGENTS 常用命令路径失效",
            lambda record: (record / "AGENTS.md").write_text(
                (record / "AGENTS.md")
                .read_text(encoding="utf-8")
                .replace("demo/demo.py", "demo/missing.py"),
                encoding="utf-8",
            ),
            "agents_commands",
        )
        inject(
            "AGENTS 常用命令选项失效",
            lambda record: (
                record / "WorkingTools/tools/demo/demo.py"
            ).write_text(
                '"""fixture 工具：输出 结论：通过。"""\n', encoding="utf-8"
            ),
            "agents_commands",
        )
        inject(
            "笔记缺 commit.py",
            lambda record: (record / "Learning/LaTeXNotes/B00/commit.py").unlink(),
            "agents_commands",
        )

    print("自检", "通过" if ok else "不通过")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="文档层体检")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[3]))
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument(
        "--check", choices=("template_docs", "review-bindings"), help="仅检查指定项目"
    )
    ap.add_argument("--csv", type=Path, help="新建审核关联明细，拒绝覆盖")
    ap.add_argument("--json", action="store_true", help="输出审核关联 JSON")
    args = ap.parse_args()
    if args.self_test:
        return _self_test()

    root = Path(args.root)
    root = root.resolve()
    if args.check == "review-bindings":
        import review_bindings

        return review_bindings.run(root, args.csv, args.json)
    if args.csv or args.json:
        ap.error("--csv 和 --json 需要 --check review-bindings")
    print(f"工作区：{root}")
    if args.check == "template_docs":
        rep = _Report()
        _check_template_docs(root, rep)
    else:
        rep = _run_all(root)
    rep.dump()
    fails = rep.fails()
    print(f"结论：{'通过' if not fails else f'{len(fails)} 项不通过'}")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
