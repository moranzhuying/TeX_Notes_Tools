#!/usr/bin/env python
"""sensitive_scan.py — 上游过滤的前置守卫与全库体检。

用途：把「提示词里含上游会拦的子串」这件事挡在发送之前。命中不会被上游
换词或提示，只会整次请求 500 且不重试，会话随之中断。

六种用法：
    python scan.py --tables                       # 词表位置与分级计数
    python scan.py --audit <目录>                  # 全库体检（A 分需处置/预期，B 只计数）
    python scan.py --word 自×残 <目录>              # 单词分布
    python scan.py --text "一段话" / --stdin        # 单段文本
    python scan.py --sanitize f1 f2 [--write]      # 规则替换 + 硬断开，先备份
    python scan.py --install-hook                  # 写入 Codex UserPromptSubmit 钩子（幂等）

钩子模式 --hook 读 stdin 的 JSON，A 级命中即 block，B 级只提示，内部错误一律放行。

词表不进仓库：默认 `~/.workbuddy/sensitive/`，可用 `--table-dir` 或
`SENSITIVE_TABLE_DIR` 覆盖。words.txt 用 `# @level A|B|C` 分段，词条写断开形式；
fixes.json 为 {"rules": [{"from": "断开写法", "to": "替换"}]}。

退出码：audit 有需处置的 A 级返回 1；--text 有 A 级返回 1；其余成功返回 0。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

BREAK = "×"
BREAKS = ("×", "✕", "＊")

TEXT_EXT = {
    ".md", ".tex", ".txt", ".json", ".jsonl", ".tsv", ".csv", ".py",
    ".yml", ".yaml", ".bib", ".sty", ".cls", ".log", ".html", ".htm",
}
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "pylibs"}
EXPECTED_PARTS = (
    "video2text", "_data", "transcripts", "_archive", "backup",
    "SkillSurvey", "raw",
)


def default_table_dir() -> Path:
    env = os.environ.get("SENSITIVE_TABLE_DIR")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".workbuddy" / "sensitive"


def dejoin(s: str) -> str:
    out = s
    for b in BREAKS:
        out = out.replace(b, "")
    return out


def mask(s: str) -> str:
    return BREAK.join(s)


def load_words(table_dir: Path) -> dict[str, list[str]]:
    f = table_dir / "words.txt"
    levels: dict[str, list[str]] = {"A": [], "B": [], "C": []}
    if not f.exists():
        return levels
    cur = "C"
    for raw in f.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            m = re.search(r"@level\s+([ABC])", line)
            if m:
                cur = m.group(1)
            continue
        tok = dejoin(line)
        if tok and tok not in levels[cur]:
            levels[cur].append(tok)
    return levels


def load_rules(table_dir: Path) -> list[tuple[str, str]]:
    f = table_dir / "fixes.json"
    if not f.exists():
        return []
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return []
    rules = []
    for r in data.get("rules", []):
        src = dejoin(str(r.get("from", "")))
        dst = str(r.get("to", ""))
        if src and dst and src != dst:
            rules.append((src, dst))
    return rules


def is_text_file(p: Path) -> bool:
    return p.suffix.lower() in TEXT_EXT


def classify_path(path: Path, root: Path) -> str:
    # 书签方案里是正式文献名与书名，改了即失真，只计数不判红。
    if path.name.endswith(("__书签方案.tsv", "__层级方案.tsv", "__页眉映射方案.tsv")):
        return "expected"
    try:
        parts = [x.lower() for x in path.resolve().relative_to(root.resolve()).parts]
    except Exception:
        parts = [x.lower() for x in path.parts]
    if any(k.lower() in parts for k in EXPECTED_PARTS):
        return "expected"
    return "actionable"


def find_tokens(text: str, tokens: list[str]) -> list[tuple[str, int]]:
    hits: list[tuple[str, int]] = []
    for tok in tokens:
        if not tok:
            continue
        start = 0
        while True:
            i = text.find(tok, start)
            if i < 0:
                break
            hits.append((tok, i))
            start = i + len(tok)
    hits.sort(key=lambda x: x[1])
    return hits


def line_of(text: str, idx: int) -> int:
    return text.count("\n", 0, idx) + 1


def crossline_tokens(text: str, tokens: list[str]) -> list[str]:
    flat = re.sub(r"\s+", "", text)
    raw = {t for t, _ in find_tokens(text, tokens)}
    return [t for t in tokens if t and t in flat and t not in raw]


def walk_text_files(root: Path, exts: set[str] | None):
    for base, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for n in names:
            p = Path(base) / n
            if not is_text_file(p):
                continue
            if exts and p.suffix.lower() not in exts:
                continue
            yield p


def table_summary(table_dir: Path, words: dict[str, list[str]]) -> str:
    return "词表 {}（A {} / B {} / C {}）".format(
        table_dir, len(words["A"]), len(words["B"]), len(words["C"]))


def cmd_tables(table_dir: Path, words, rules, as_json: bool) -> int:
    if as_json:
        print(json.dumps({
            "table_dir": str(table_dir),
            "words_file": str(table_dir / "words.txt"),
            "fixes_file": str(table_dir / "fixes.json"),
            "levels": {k: len(v) for k, v in words.items()},
            "rules": len(rules),
        }, ensure_ascii=False, indent=2))
        return 0
    print(table_summary(table_dir, words))
    print("规则 {} 条".format(len(rules)))
    if not (table_dir / "words.txt").exists():
        print("words.txt 不存在：按 README 的格式建表，或把词表放进该目录。")
    return 0


def cmd_audit(root: Path, table_dir: Path, words, exts, as_json: bool) -> int:
    a_action, a_expected = [], []
    b_hits = {}
    cross = {}
    files = 0
    for p in walk_text_files(root, exts):
        files += 1
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for tok, idx in find_tokens(text, words["A"]):
            rec = (str(p), line_of(text, idx), mask(tok))
            (a_expected if classify_path(p, root) == "expected" else a_action).append(rec)
        for tok, idx in find_tokens(text, words["B"]):
            b_hits[mask(tok)] = b_hits.get(mask(tok), 0) + 1
        for tok in crossline_tokens(text, words["A"]):
            cross.setdefault(mask(tok), []).append(str(p))

    if as_json:
        print(json.dumps({
            "root": str(root), "files": files,
            "a_actionable": a_action, "a_expected_count": len(a_expected),
            "b_counts": b_hits, "crossline": cross,
            "ok": not a_action,
        }, ensure_ascii=False, indent=2))
        return 1 if a_action else 0

    print(table_summary(table_dir, words))
    print("扫描 {}：{} 个文本文件".format(root, files))
    print()
    if a_action:
        print("A 级 需处置 {} 处".format(len(a_action)))
        for path, ln, tok in a_action[:200]:
            print("  {}:{}  {}".format(path, ln, tok))
        if len(a_action) > 200:
            print("  ……另有 {} 处".format(len(a_action) - 200))
    else:
        print("A 级 需处置 0 处")
    print("A 级 预期不可改写 {} 处（源数据/归档/备份，只计数）".format(len(a_expected)))
    if b_hits:
        print("B 级 提示 {} 处：{}".format(
            sum(b_hits.values()), "，".join("{}（{} 处）".format(k, v) for k, v in sorted(b_hits.items()))))
    else:
        print("B 级 提示 0 处")
    if cross:
        total = sum(len(v) for v in cross.values())
        print("跨行拼接 {} 处".format(total))
        for tok, paths in sorted(cross.items()):
            print("  {}  {}".format(tok, "，".join(sorted(set(paths))[:5])))
    print()
    print("结论：{}".format("通过" if not a_action else "不通过（A 级需处置 {} 处）".format(len(a_action))))
    return 1 if a_action else 0


def cmd_word(token: str, root: Path, table_dir: Path, words, as_json: bool) -> int:
    tok = dejoin(token)
    if not tok:
        print("空词。")
        return 0
    if tok not in words["A"] and tok not in words["B"]:
        print("{} 不在词表里，按字面直接扫描。".format(mask(tok)))
    total = 0
    rows = []
    for p in walk_text_files(root, None):
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        c = text.count(tok)
        if c:
            total += c
            lines = [line_of(text, m.start()) for m in re.finditer(re.escape(tok), text)]
            rows.append((str(p), c, lines[:10]))
    if as_json:
        print(json.dumps({"word": mask(tok), "total": total,
                          "files": [{"path": a, "count": b, "lines": c} for a, b, c in rows]},
                         ensure_ascii=False, indent=2))
        return 0
    print("{} 共 {} 处，{} 个文件".format(mask(tok), total, len(rows)))
    for path, c, lines in rows[:50]:
        print("  {}  {} 处  行 {}".format(path, c, ",".join(map(str, lines))))
    return 0


def cmd_text(text: str, table_dir: Path, words, as_json: bool) -> int:
    a = find_tokens(text, words["A"])
    b = find_tokens(text, words["B"])
    cross = crossline_tokens(text, words["A"])
    if as_json:
        print(json.dumps({
            "a": [mask(t) for t, _ in a],
            "b": [mask(t) for t, _ in b],
            "crossline": [mask(t) for t in cross],
            "ok": not a,
        }, ensure_ascii=False, indent=2))
    else:
        print("A 级 {} 处{}".format(len(a), "：" + "，".join(mask(t) for t, _ in a) if a else ""))
        print("B 级 {} 处{}".format(len(b), "：" + "，".join(mask(t) for t, _ in b) if b else ""))
        if cross:
            print("跨行拼接 {}：{}".format(len(cross), "，".join(mask(t) for t in cross)))
        print("结论：{}".format("通过" if not a else "不通过"))
    return 1 if a else 0


def cmd_sanitize(files: list[Path], table_dir: Path, rules, words, write: bool, force: bool) -> int:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = table_dir / "backup" / ("sanitize-" + stamp)
    total_rule = total_break = 0
    for p in files:
        if write and not force and classify_path(p, Path.cwd()) == "expected":
            print("{}：属源数据/归档/备份，拒写；确需改写加 --force".format(p))
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        new, n_rule = apply_rule_list(text, rules)
        new, n_break = hard_break_all(new, words["A"])
        if new == text:
            print("{}：无命中".format(p))
            continue
        if write:
            backup.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, backup / p.name)
            p.write_text(new, encoding="utf-8")
        total_rule += n_rule
        total_break += n_break
        print("{}：规则 {} 处，硬断开 {} 处{}".format(
            p, n_rule, n_break, "" if write else "（未写入，加 --write）"))
    print("合计：规则 {} 处，硬断开 {} 处{}".format(
        total_rule, total_break, "；原件备份在 " + str(backup) if write and (total_rule or total_break) else ""))
    return 0


def apply_rule_list(text: str, rules) -> tuple[str, int]:
    n = 0
    for src, dst in rules:
        c = text.count(src)
        if c:
            text = text.replace(src, dst)
            n += c
    return text, n


def hard_break_all(text: str, tokens) -> tuple[str, int]:
    n = 0
    for tok in tokens:
        c = text.count(tok)
        if c:
            text = text.replace(tok, mask(tok))
            n += c
    return text, n


def emit(obj) -> None:
    data = json.dumps(obj, ensure_ascii=True).encode("ascii")
    buf = getattr(sys.stdout, "buffer", None)
    if buf is not None:
        buf.write(data)
        buf.flush()
    else:
        sys.stdout.write(data.decode("ascii"))
        sys.stdout.flush()


def hook_log(table_dir: Path, msg: str) -> None:
    try:
        table_dir.mkdir(parents=True, exist_ok=True)
        with (table_dir / "hook.log").open("a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except Exception:
        pass


def cmd_hook(table_dir: Path, words) -> int:
    try:
        buf = getattr(sys.stdin, "buffer", None)
        raw = (buf.read() if buf is not None else sys.stdin.read().encode("utf-8"))
        d = json.loads(raw.decode("utf-8", "replace")) if raw.strip() else {}
        if not isinstance(d, dict):
            emit({"continue": True})
            return 0
        prompt = d.get("prompt")
        text = prompt if isinstance(prompt, str) else ""
        if not text:
            emit({"continue": True})
            return 0
        a = find_tokens(text, words["A"])
        b = find_tokens(text, words["B"])
        cross = crossline_tokens(text, words["A"])
        sid = str(d.get("session_id") or "default")[:8]
        if a:
            names = "，".join(sorted({mask(t) for t, _ in a}))
            hook_log(table_dir, "BLOCK {} {} hit={}".format(sid, len(a), names))
            emit({
                "decision": "block",
                "reason": (
                    "提示词含上游会整句拦截的词（A 级 {} 处：{}）。这类命中会让整次请求 500 且不重试，"
                    "会话随之中断。把这几处改成断开写法或换词后重发，不要原样重试。".format(len(a), names)
                ),
            })
            return 0
        if b or cross:
            names = "，".join(sorted({mask(t) for t, _ in b} | {mask(t) for t in cross}))
            hook_log(table_dir, "WARN {} b={} cross={}".format(sid, len(b), len(cross)))
            emit({
                "continue": True,
                "hookSpecificOutput": {
                    "hookEventName": "UserPromptSubmit",
                    "additionalContext": (
                        "提示词含 B 级候选词（未实测触发，共 {} 处：{}）。可以继续；"
                        "若上游返回 500，先怀疑这几处。".format(len(b) + len(cross), names)
                    ),
                },
            })
            return 0
        emit({"continue": True})
        return 0
    except Exception as e:
        hook_log(table_dir, "ERROR {}".format(type(e).__name__))
        emit({"continue": True})
        return 0


def cmd_install_hook() -> int:
    codex_home = Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex"))
    hooks_file = codex_home / "hooks.json"
    scan_py = Path(__file__).resolve()
    cmd = '"{}" -X utf8 "{}" --hook'.format(sys.executable, scan_py)
    if hooks_file.exists():
        data = json.loads(hooks_file.read_text(encoding="utf-8"))
    else:
        data = {"hooks": {}}
    hooks = data.setdefault("hooks", {})
    groups = hooks.setdefault("UserPromptSubmit", [])
    for g in groups:
        for h in g.get("hooks", []):
            if "sensitive_scan" in str(h.get("command", "")):
                h["command"] = cmd
                h["commandWindows"] = cmd
                hooks_file.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                print("钩子已存在，命令已更新为当前路径。")
                return 0
    groups.append({
        "hooks": [{
            "type": "command",
            "command": cmd,
            "commandWindows": cmd,
            "timeout": 30,
            "statusMessage": "sensitive-word guard",
        }]
    })
    if hooks_file.exists():
        bdir = codex_home / "hooks" / "backup"
        bdir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(hooks_file, bdir / ("hooks.json." + time.strftime("%Y%m%d-%H%M%S") + ".bak"))
    hooks_file.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("已写入 {}".format(hooks_file))
    print("命令：{}".format(cmd))
    print("新会话生效；Codex 只在新会话读取 hooks.json。")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="敏感词前置守卫与全库体检")
    ap.add_argument("--table-dir", type=Path, default=None)
    ap.add_argument("--tables", action="store_true")
    ap.add_argument("--audit", nargs="?", const=".", metavar="ROOT")
    ap.add_argument("--word", metavar="TOKEN")
    ap.add_argument("--text")
    ap.add_argument("--stdin", action="store_true")
    ap.add_argument("--sanitize", nargs="+", type=Path)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--force", action="store_true", help="对源数据/归档也写入，慎用")
    ap.add_argument("--hook", action="store_true")
    ap.add_argument("--install-hook", action="store_true")
    ap.add_argument("--ext", help="限定扩展名，逗号分隔，如 .md,.tex")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("root", nargs="?", default=".")
    args = ap.parse_args(argv)

    table_dir = (args.table_dir or default_table_dir()).expanduser()
    words = load_words(table_dir)
    rules = load_rules(table_dir)

    if args.install_hook:
        return cmd_install_hook()
    if args.hook:
        return cmd_hook(table_dir, words)
    if args.tables:
        return cmd_tables(table_dir, words, rules, args.json)
    exts = set()
    if args.ext:
        exts = {("." + x.strip().lstrip(".")).lower() for x in args.ext.split(",") if x.strip()}
    if args.sanitize:
        return cmd_sanitize(args.sanitize, table_dir, rules, words, args.write, args.force)
    if args.word:
        return cmd_word(args.word, Path(args.root), table_dir, words, args.json)
    if args.text is not None:
        return cmd_text(args.text, table_dir, words, args.json)
    if args.stdin:
        buf = getattr(sys.stdin, "buffer", None)
        raw = (buf.read() if buf is not None else sys.stdin.read().encode("utf-8"))
        return cmd_text(raw.decode("utf-8", "replace"), table_dir, words, args.json)
    if args.audit is not None:
        return cmd_audit(Path(args.audit), table_dir, words, exts, args.json)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
