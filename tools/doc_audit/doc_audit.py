#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""doc_audit.py — 文档层体检

把 2026-11-27 文档整理时用的判据固化成可重复运行的检查。七项：

1. `spec_copy`   `项目规范.md` 与 `.workbuddy/refs/REF-spec.md` 是否同一份（sha256）。
2. `limits`      `MEMORY.md` ≤ 4000 字符、项目 `AGENTS.md` ≤ 8000 字符（注入上限）。
3. `sty`         `structure.sty` 副本总数与同源组大小（11 同源 + 2 分叉）。
4. `coverage`    README / CHANGELOG / Source / GLOSSARY / `<缩写>_Content.md` 的实测覆盖数，
                 与 `项目规范.md` §2.1 表里写的数字对比。
5. `catalog`     每份 `*_Content.md` 里的 TeX 路径是否存在，条目数是否对得上 Materials 台账。
6. `dangling`    活文档里被反引号引用的 `checkpoint-*.md` / `REF-*.md` / 相对路径文件是否存在。
7. `lag`         `CHANGELOG.md` 落后最后一次提交的天数（> 30 天报警）。

口径（来自本仓库三次修检查器的教训）：
  · 排除 `backup/`、`_archive/`、`testbed/`、`cache/`、`tmp/`、`tools/inputs/`；
  · `checkpoint-*.md` 在 `.workbuddy/` 顶层，`REF-*.md` 在 `.workbuddy/refs/` 与 `~/.workbuddy/refs/`；
  · 仓库内 `README.md` / `CHANGELOG.md` / `Source.md` / `GLOSSARY.md` 一并纳入；
  · 计数按唯一的（来源文件，目标名）对，不按行；每日日志 `.workbuddy/memory/*.md` 不扫，
    它是历史记录，引用随文件删除而失效属预期，回溯靠 `REF-checkpoint-rename.md` 对照表；
  · `REF-checkpoint-rename.md` 与含「替代 / 并入 / 合并 / 已删 / 旧名 / 改名 / 归档」的句子豁免。

用法：
    python -X utf8 Tools/tools/doc_audit/doc_audit.py            # 全量体检
    python -X utf8 Tools/tools/doc_audit/doc_audit.py --self-test # 先验证本脚本能抓错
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

SKIP = ("backup", "_archive", "testbed", "cache", "tmp", "tools/inputs")
STY_TOTAL, STY_MAJOR = 13, 11
LIMITS = {"MEMORY.md": 4000, "AGENTS.md": 8000}
LAG_WARN = 30
EXEMPT_WORDS = ("替代", "并入", "合并", "已删", "旧名", "改名", "归档",
                "不是", "旧版", "不存在")
SPEC_ROWS = {"README.md": "README.md", "CHANGELOG.md": "CHANGELOG.md",
             "Source.md": "Source.md", "GLOSSARY.md": "GLOSSARY.md",
             "_Content": "<缩写>_Content.md"}


class Report:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []

    def add(self, level: str, code: str, msg: str) -> None:
        self.rows.append((level, code, msg))

    def fails(self) -> list[tuple[str, str, str]]:
        return [r for r in self.rows if r[0] == "FAIL"]

    def dump(self) -> None:
        width = max(len(c) for _, c, _ in self.rows) if self.rows else 8
        for level, code, msg in self.rows:
            print(f"  [{level}] {code.ljust(width)}  {msg}")


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def books(root: Path) -> list[Path]:
    notes = root / "LaTeX_Notes"
    return sorted(d for d in notes.iterdir()
                  if d.is_dir() and ((d / "Content").is_dir() or (d / "Materials").is_dir()))


# ---------- 1 规范副本 ----------
def check_spec_copy(root: Path, rep: Report) -> None:
    a, b = root / "项目规范.md", root / ".workbuddy/refs/REF-spec.md"
    if not a.is_file() or not b.is_file():
        rep.add("FAIL", "spec_copy", f"缺文件：{a.name} 或 REF-spec.md")
        return
    same = sha(a) == sha(b)
    rep.add("PASS" if same else "FAIL", "spec_copy",
            f"sha256 前 8 位 {sha(a)[:8]} / {sha(b)[:8]}；改完规范须跑 spec_sync --sync")


# ---------- 2 字符上限 ----------
def check_limits(root: Path, rep: Report) -> None:
    for name, cap in LIMITS.items():
        p = (root / ".workbuddy/memory" / name) if name == "MEMORY.md" else (root / name)
        if not p.is_file():
            rep.add("FAIL", "limits", f"缺 {p.relative_to(root)}")
            continue
        n = len(p.read_text(encoding="utf-8"))
        rep.add("PASS" if n <= cap else "FAIL", "limits",
                f"{p.relative_to(root).as_posix()} {n} 字符 / 上限 {cap}")


# ---------- 3 structure.sty 分组 ----------
def check_sty(root: Path, rep: Report) -> None:
    """只比笔记仓库与 Template 下的家族样式；outputs 里的历史副本不算。"""
    groups: dict[str, list[str]] = {}
    cands = list((root / "LaTeX_Notes").glob("*/structure.sty")) + \
            list((root / "Template").glob("*/structure.sty"))
    for p in cands:
        rel = p.relative_to(root).as_posix()
        if any(s in rel for s in SKIP):
            continue
        groups.setdefault(sha(p)[:12], []).append(rel)
    total = sum(len(v) for v in groups.values())
    major = max((len(v) for v in groups.values()), default=0)
    ok = total == STY_TOTAL and major == STY_MAJOR
    detail = "；".join(f"{h}({len(v)})" for h, v in sorted(groups.items(), key=lambda kv: -len(kv[1])))
    rep.add("PASS" if ok else "FAIL", "sty",
            f"共 {total} 份，最大同源组 {major} 份（期望 {STY_TOTAL} / {STY_MAJOR}）：{detail}")


# ---------- 4 覆盖数 ----------
def claimed(spec: str, key: str) -> tuple[int, int] | None:
    label = SPEC_ROWS[key]
    for line in spec.splitlines():
        if line.startswith(f"| `{label}`"):
            m = re.search(r"(\d+)/(\d+)", line)
            if m:
                return int(m.group(1)), int(m.group(2))
    return None


def check_coverage(root: Path, rep: Report) -> None:
    spec_p = root / "项目规范.md"
    spec = spec_p.read_text(encoding="utf-8") if spec_p.is_file() else ""
    bs = books(root)
    have = {k: 0 for k in SPEC_ROWS}
    for b in bs:
        if (b / "README.md").is_file():
            have["README.md"] += 1
        if (b / "CHANGELOG.md").is_file():
            have["CHANGELOG.md"] += 1
        if (b / "Source.md").is_file():
            have["Source.md"] += 1
        if (b / "GLOSSARY.md").is_file():
            have["GLOSSARY.md"] += 1
        if list(b.glob("*_Content.md")):
            have["_Content"] += 1
    for key, got in have.items():
        claim = claimed(spec, key)
        if claim is None:
            rep.add("FAIL", "coverage", f"规范 §2.1 找不到 `{SPEC_ROWS[key]}` 那一行，无法比对")
            continue
        ok = (got, len(bs)) == claim
        rep.add("PASS" if ok else "FAIL", "coverage",
                f"{SPEC_ROWS[key]} 实测 {got}/{len(bs)}，规范写 {claim[0]}/{claim[1]}")


# ---------- 5 目录清单 ----------
TEX_IN_CAT = re.compile(r"(Content/[^\s`；;）)]+\.tex)")


def check_catalog(root: Path, rep: Report) -> None:
    for b in books(root):
        for cat in sorted(b.glob("*_Content.md")):
            text = cat.read_text(encoding="utf-8")
            # 兼容两种体例：`TeX \`path\`` 与「（path；链启用：False）」；台账字段可能一条列两路径
            texs = [m.group(1) for m in TEX_IN_CAT.finditer(text)]
            n_fields = len(re.findall(r"TeX `", text)) or len(texs)
            bad = [t for t in texs if not (b / t).is_file()]
            led = list((b / "Materials").glob("C*/[SA]*/N*/record.md")) + \
                  list((b / "Materials").glob("C*/N*/record.md")) + \
                  list((b / "Materials").glob("C*/[SA]*/record.md")) + \
                  list((b / "Materials").glob("A*/record.md"))
            leaves = [p.relative_to(b).as_posix() for p in (b / "Content").rglob("*.tex")
                      if p.name not in ("index.tex", "intro.tex") and "Summary" not in p.parts]
            seen = set(texs)
            unbound = [t for t in leaves if t not in seen]
            ok = bool(texs) and not bad and not unbound
            rep.add("PASS" if ok else "FAIL", "catalog",
                    f"{b.name}/{cat.name} 条目 {n_fields}、台账 {len(led)}、"
                    f"失效路径 {len(bad)}、未入清单的正文 {len(unbound)}"
                    + (f"，例 {bad[0]}" if bad else "")
                    + (f"，例 {unbound[0]}" if unbound else ""))
            if n_fields != len(led):
                rep.add("WARN", "catalog", f"{b.name} 条目与台账条数不等（{n_fields} vs {len(led)}）")


# ---------- 6 悬空引用 ----------
REF_PAT = re.compile(r"`((?:checkpoint-|REF-)[^`\s]+?\.md)`")
REL_PAT = re.compile(r"`((?:\.workbuddy|LaTeX_Notes|Tools|outputs)/[^`\s]+?\.(?:md|py))`")


def scope_files(root: Path) -> list[Path]:
    pats = ["项目规范.md", "AGENTS.md", ".workbuddy/*.md", ".workbuddy/refs/*.md",
            "LaTeX_Notes/*/README.md", "LaTeX_Notes/*/CHANGELOG.md",
            "LaTeX_Notes/*/Source.md", "LaTeX_Notes/*/GLOSSARY.md", "LaTeX_Notes/*/*_Content.md"]
    out: list[Path] = []
    for pat in pats:
        out += [p for p in root.glob(pat) if p.is_file()]
    return sorted(set(out))


RENAME_ROW = re.compile(r"^\|\s*`([^`]+\.md)`\s*\|\s*`([^`]+\.md)`\s*\|")


def rename_map(root: Path) -> dict[str, str]:
    """旧名 → 现名；REF-checkpoint-rename.md 是旧档名唯一的对照来源。"""
    p = root / ".workbuddy/refs/REF-checkpoint-rename.md"
    if not p.is_file():
        return {}
    out = {}
    for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
        m = RENAME_ROW.match(ln.strip())
        if m:
            out[m.group(1)] = m.group(2)
    return out


def resolve(root: Path, name: str, renames: dict[str, str] | None = None) -> bool:
    if name.startswith("checkpoint-"):
        if (root / ".workbuddy" / name).is_file():
            return True
        new = (renames or {}).get(name)
        return bool(new) and (root / ".workbuddy" / new).is_file()
    if name.startswith("REF-"):
        return ((root / ".workbuddy/refs" / name).is_file()
                or (Path(os.path.expanduser("~/.workbuddy/refs")) / name).is_file())
    if (root / name).is_file():
        return True
    if name.startswith(".workbuddy/"):
        base = name.split("/", 1)[1]
        new = (renames or {}).get(base)
        return bool(new) and (root / ".workbuddy" / new).is_file()
    return False


def is_placeholder(name: str) -> bool:
    """`LaTeX_Notes/<Book>/GLOSSARY.md`、`{a,b}.py`、`YYYY-MM-DD.md` 这类是写法示例。"""
    return any(ch in name for ch in "<>{}*") or "YYYY" in name


def check_dangling(root: Path, rep: Report) -> None:
    files = scope_files(root)
    pairs: set[tuple[str, str]] = set()
    for f in files:
        if f.name == "REF-checkpoint-rename.md":
            continue
        for ln in f.read_text(encoding="utf-8", errors="replace").splitlines():
            if any(w in ln for w in EXEMPT_WORDS):
                continue
            for pat in (REF_PAT, REL_PAT):
                for m in pat.finditer(ln):
                    if not is_placeholder(m.group(1)):
                        pairs.add((f.relative_to(root).as_posix(), m.group(1)))
    renames = rename_map(root)
    bad = sorted(p for p in pairs if not resolve(root, p[1], renames))
    scanned = len(files)
    if scanned == 0:
        rep.add("FAIL", "dangling", "没有扫到任何文档，口径失效")
        return
    rep.add("PASS" if not bad else "FAIL", "dangling",
            f"扫描 {scanned} 份、引用对 {len(pairs)} 个、失效 {len(bad)}"
            + ("" if not bad else "：" + "；".join(f"{s}→{t}" for s, t in bad[:4])))


# ---------- 7 CHANGELOG 滞后 ----------
def last_commit(repo: Path) -> int | None:
    try:
        out = subprocess.run(["git", "-C", str(repo), "log", "-1", "--format=%ct"],
                             capture_output=True, text=True, timeout=20)
        return int(out.stdout.strip()) if out.returncode == 0 and out.stdout.strip() else None
    except Exception:                                     # noqa: BLE001
        return None


def check_lag(root: Path, rep: Report) -> None:
    rows = []
    for b in books(root):
        cl = b / "CHANGELOG.md"
        if not (cl.is_file() and (b / ".git").exists()):
            continue
        ts = last_commit(b)
        if ts is None:
            continue
        days = (cl.stat().st_mtime - ts) / 86400
        rows.append((b.name, days))
        if days > LAG_WARN:
            rep.add("WARN", "lag", f"{b.name} CHANGELOG 落后 {days:.0f} 天（阈值 {LAG_WARN}）")
    if not rows:
        rep.add("FAIL", "lag", "没有可比的仓库")
        return
    worst = max(rows, key=lambda r: r[1])
    rep.add("PASS", "lag", f"比对 {len(rows)} 个仓库，最大滞后 {worst[1]:.0f} 天（{worst[0]}）")


# ---------- 自检 ----------
def build_fixture(root: Path) -> None:
    (root / ".workbuddy/refs").mkdir(parents=True)
    (root / ".workbuddy/memory").mkdir(parents=True)
    spec = "\n".join([
        "| `README.md` | **静态** | 说明 | 1/1 |",
        "| `CHANGELOG.md` | **动态** | 见 §3.1 | 1/1 |",
        "| `Source.md` | **静态** | 来源 | 1/1 |",
        "| `GLOSSARY.md` | 动态 | 术语 | 1/1 |",
        "| `<缩写>_Content.md` | 静态 | 目录清单 | 1/1 |",
    ])
    (root / "项目规范.md").write_text(spec, encoding="utf-8")
    (root / ".workbuddy/refs/REF-spec.md").write_text(spec, encoding="utf-8")
    (root / ".workbuddy/memory/MEMORY.md").write_text("短记忆", encoding="utf-8")
    (root / "AGENTS.md").write_text("规则", encoding="utf-8")

    b = root / "LaTeX_Notes/BookA"
    (b / "Materials/C01/S01/N01").mkdir(parents=True)
    (b / "Content/C01/S01").mkdir(parents=True)
    (b / "Content/C01/S01/one.tex").write_text("x", encoding="utf-8")
    (b / "Materials/C01/S01/N01/record.md").write_text("- TeX：Content/C01/S01/one.tex\n",
                                                       encoding="utf-8")
    for name in ("README.md", "CHANGELOG.md", "Source.md", "GLOSSARY.md"):
        (b / name).write_text(f"# {name}\n", encoding="utf-8")
    (b / "A_Content.md").write_text(
        "# 台账\n\n- C01/S01/N01：one；TeX `Content/C01/S01/one.tex`；Materials/C01/S01/N01\n",
        encoding="utf-8")
    subprocess.run(["git", "-C", str(b), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(b), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(b), "-c", "user.email=t@example.com",
                    "-c", "user.name=fixture", "commit", "-qm", "init"], check=True)

    for i in range(STY_MAJOR):
        d = root / f"LaTeX_Notes/B{i:02d}"
        d.mkdir(parents=True)
        (d / "structure.sty").write_text("same", encoding="utf-8")
    for name in ("Template/Beamer", "Template/Article"):
        d = root / name
        d.mkdir(parents=True)
        (d / "structure.sty").write_text("fork-" + name, encoding="utf-8")


def run_all(root: Path) -> Report:
    rep = Report()
    check_spec_copy(root, rep)
    check_limits(root, rep)
    check_sty(root, rep)
    check_coverage(root, rep)
    check_catalog(root, rep)
    check_dangling(root, rep)
    check_lag(root, rep)
    return rep


def self_test() -> int:
    print("== 自检：构造干净仓应零 FAIL，再逐项注入错误应各自命中 ==")
    ok = True
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "ws"
        root.mkdir()
        build_fixture(root)
        clean = run_all(root)
        if clean.fails():
            ok = False
            print("  干净仓出现 FAIL：")
            for f in clean.fails():
                print("   ", f)
        else:
            print("  干净仓：无 FAIL")

        def inject(name: str, mutator, expect: str) -> None:
            nonlocal ok
            with tempfile.TemporaryDirectory() as td2:
                r2 = Path(td2) / "ws"
                shutil.copytree(root, r2)
                mutator(r2)
                rep = run_all(r2)
                hit = any(c == expect for _, c, _ in rep.fails())
                print(f"  注入 {name}: {'命中' if hit else '未命中（失败）'} -> {expect}")
                if not hit:
                    ok = False

        inject("规范副本分叉", lambda r: (r / ".workbuddy/refs/REF-spec.md")
               .write_text("改过", encoding="utf-8"), "spec_copy")
        inject("MEMORY 超限", lambda r: (r / ".workbuddy/memory/MEMORY.md")
               .write_text("长" * 5000, encoding="utf-8"), "limits")
        inject("多出一份 sty", lambda r: ((r / "LaTeX_Notes/BookA/structure.sty")
               .write_text("extra", encoding="utf-8")), "sty")
        inject("README 缺失", lambda r: (r / "LaTeX_Notes/BookA/README.md").unlink(), "coverage")
        inject("清单路径失效", lambda r: (r / "LaTeX_Notes/BookA/A_Content.md")
               .write_text("# 台账\n\n- C01/S01/N01：x；TeX `Content/none.tex`；Materials/C01/S01/N01\n",
                           encoding="utf-8"), "catalog")
        inject("悬空检查点引用", lambda r: (r / "LaTeX_Notes/BookA/README.md")
               .write_text("# README\n\n见 `checkpoint-not-exist.md`。\n", encoding="utf-8"), "dangling")
        inject("新增未入库的正文", lambda r: (r / "LaTeX_Notes/BookA/Content/C01/S01/two.tex")
               .write_text("y", encoding="utf-8"), "catalog")

    print("自检", "通过" if ok else "不通过")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="文档层体检")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[3]))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()

    root = Path(a.root)
    print(f"工作区：{root}")
    rep = run_all(root)
    rep.dump()
    fails = rep.fails()
    print(f"结论：{'通过' if not fails else f'{len(fails)} 项不通过'}")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
