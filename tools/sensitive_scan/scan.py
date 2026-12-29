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

钩子模式 --hook 读 stdin 的 JSON，A 级命中即 block，B 级只提示，
内部错误一律放行。

词表不进仓库：默认 `~/.workbuddy/sensitive/`，可用 `--table-dir` 或
`SENSITIVE_TABLE_DIR` 覆盖。words.txt 用 `# @level A|B|C` 分段，
词条写断开形式；
fixes.json 为 {"rules": [{"from": "断开写法", "to": "替换"}]}。

退出码：audit 有需处置的 A 级返回 1；--text 有 A 级返回 1；其余成功返回
0。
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

_BREAK = "×"
_BREAKS = ("×", "✕", "＊")

_TEXT_EXT = {
    ".md",
    ".tex",
    ".txt",
    ".json",
    ".jsonl",
    ".tsv",
    ".csv",
    ".py",
    ".yml",
    ".yaml",
    ".bib",
    ".sty",
    ".cls",
    ".log",
    ".html",
    ".htm",
}
_SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "pylibs"}
_EXPECTED_PARTS = (
    "video2text",
    "_data",
    "transcripts",
    "_archive",
    "backup",
    "raw",
)


def _default_table_dir() -> Path:
    env = os.environ.get("SENSITIVE_TABLE_DIR")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".workbuddy" / "sensitive"


def _dejoin(text: str) -> str:
    out = text
    for item in _BREAKS:
        out = out.replace(item, "")
    return out


def _mask(text: str) -> str:
    return _BREAK.join(text)


def _load_words(table_dir: Path) -> dict[str, list[str]]:
    path = table_dir / "words.txt"
    levels: dict[str, list[str]] = {"A": [], "B": [], "C": []}
    if not path.exists():
        return levels
    cur = "C"
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            match = re.search(r"@level\s+([ABC])", line)
            if match:
                cur = match.group(1)
            continue
        tok = _dejoin(line)
        if tok and tok not in levels[cur]:
            levels[cur].append(tok)
    return levels


def _load_rules(table_dir: Path) -> list[tuple[str, str]]:
    path = table_dir / "fixes.json"
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    rules = []
    for record in data.get("rules", []):
        src = _dejoin(str(record.get("from", "")))
        dst = str(record.get("to", ""))
        if src and dst and src != dst:
            rules.append((src, dst))
    return rules


def _is_text_file(path: Path) -> bool:
    return path.suffix.lower() in _TEXT_EXT


def _classify_path(path: Path, root: Path) -> str:
    # 书签方案里是正式文献名与书名，改了即失真，只计数不判红。
    if path.name.endswith(("__书签方案.tsv", "__层级方案.tsv", "__页眉映射方案.tsv")):
        return "expected"
    try:
        parts = [x.lower() for x in path.resolve().relative_to(root.resolve()).parts]
    except Exception:
        parts = [x.lower() for x in path.parts]
    if any(k.lower() in parts for k in _EXPECTED_PARTS):
        return "expected"
    return "actionable"


def _find_tokens(text: str, tokens: list[str]) -> list[tuple[str, int]]:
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


def _line_of(text: str, idx: int) -> int:
    return text.count("\n", 0, idx) + 1


def _crossline_tokens(text: str, tokens: list[str]) -> list[str]:
    flat = re.sub(r"\s+", "", text)
    raw = {title for title, _ in _find_tokens(text, tokens)}
    return [token for token in tokens if token and token in flat and token not in raw]


def _walk_text_files(root: Path, exts: set[str] | None):
    for base, dirs, names in os.walk(root):
        dirs[:] = [directory for directory in dirs if directory not in _SKIP_DIRS]
        for name in names:
            path = Path(base) / name
            if not _is_text_file(path):
                continue
            if exts and path.suffix.lower() not in exts:
                continue
            yield path


def _table_summary(table_dir: Path, words: dict[str, list[str]]) -> str:
    return (
        f"词表 {table_dir}（A {len(words['A'])} / B {len(words['B'])} / "
        f"C {len(words['C'])}）"
    )


def _cmd_tables(table_dir: Path, words, rules, as_json: bool) -> int:
    if as_json:
        print(
            json.dumps(
                {
                    "table_dir": str(table_dir),
                    "words_file": str(table_dir / "words.txt"),
                    "fixes_file": str(table_dir / "fixes.json"),
                    "levels": {k: len(value) for k, value in words.items()},
                    "rules": len(rules),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    print(_table_summary(table_dir, words))
    print(f"规则 {len(rules)} 条")
    if not (table_dir / "words.txt").exists():
        print("words.txt 不存在：按 README 的格式建表，或把词表放进该目录。")
    return 0


def _cmd_audit(root: Path, table_dir: Path, words, exts, as_json: bool) -> int:
    a_action, a_expected = [], []
    b_hits = {}
    cross = {}
    files = 0
    for item in _walk_text_files(root, exts):
        files += 1
        try:
            text = item.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for tok, idx in _find_tokens(text, words["A"]):
            rec = (str(item), _line_of(text, idx), _mask(tok))
            (
                a_expected if _classify_path(item, root) == "expected" else a_action
            ).append(rec)
        for tok, idx in _find_tokens(text, words["B"]):
            b_hits[_mask(tok)] = b_hits.get(_mask(tok), 0) + 1
        for tok in _crossline_tokens(text, words["A"]):
            cross.setdefault(_mask(tok), []).append(str(item))

    if as_json:
        print(
            json.dumps(
                {
                    "root": str(root),
                    "files": files,
                    "a_actionable": a_action,
                    "a_expected_count": len(a_expected),
                    "b_counts": b_hits,
                    "crossline": cross,
                    "ok": not a_action,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1 if a_action else 0

    print(_table_summary(table_dir, words))
    print(f"扫描 {root}：{files} 个文本文件")
    print()
    if a_action:
        print(f"A 级 需处置 {len(a_action)} 处")
        for path, ln, tok in a_action[:200]:
            print(f"  {path}:{ln}  {tok}")
        if len(a_action) > 200:
            print(f"  ……另有 {len(a_action) - 200} 处")
    else:
        print("A 级 需处置 0 处")
    print(f"A 级 预期不可改写 {len(a_expected)} 处（源数据/归档/备份，只计数）")
    if b_hits:
        print(
            f"B 级 提示 {sum(b_hits.values())} 处："
            + "，".join(f"{k}（{value} 处）" for k, value in sorted(b_hits.items()))
        )
    else:
        print("B 级 提示 0 处")
    if cross:
        total = sum(len(value) for value in cross.values())
        print(f"跨行拼接 {total} 处")
        for tok, paths in sorted(cross.items()):
            print(f"  {tok}  {'，'.join(sorted(set(paths))[:5])}")
    print()
    print(
        f"结论：{('通过' if not a_action else f'不通过（A 级需处置 {len(a_action)} 处）')}"
    )
    return 1 if a_action else 0


def _cmd_word(token: str, root: Path, table_dir: Path, words, as_json: bool) -> int:
    tok = _dejoin(token)
    if not tok:
        print("空词。")
        return 0
    if tok not in words["A"] and tok not in words["B"]:
        print(f"{_mask(tok)} 不在词表里，按字面直接扫描。")
    total = 0
    rows = []
    for item in _walk_text_files(root, None):
        try:
            text = item.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        chapter = text.count(tok)
        if chapter:
            total += chapter
            lines = [
                _line_of(text, match.start())
                for match in re.finditer(re.escape(tok), text)
            ]
            rows.append((str(item), chapter, lines[:10]))
    if as_json:
        print(
            json.dumps(
                {
                    "word": _mask(tok),
                    "total": total,
                    "files": [
                        {"path": item, "count": block, "lines": chapter}
                        for item, block, chapter in rows
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    print(f"{_mask(tok)} 共 {total} 处，{len(rows)} 个文件")
    for path, chapter, lines in rows[:50]:
        print(f"  {path}  {chapter} 处  行 {','.join(map(str, lines))}")
    return 0


def _cmd_text(text: str, table_dir: Path, words, as_json: bool) -> int:
    value = _find_tokens(text, words["A"])
    item = _find_tokens(text, words["B"])
    cross = _crossline_tokens(text, words["A"])
    if as_json:
        print(
            json.dumps(
                {
                    "a": [_mask(title) for title, _ in value],
                    "b": [_mask(title) for title, _ in item],
                    "crossline": [_mask(title) for title in cross],
                    "ok": not value,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(
            f"A 级 {len(value)} 处{'：' + '，'.join((_mask(title) for title, _ in value)) if value else ''}"
        )
        print(
            f"B 级 {len(item)} 处{'：' + '，'.join((_mask(title) for title, _ in item)) if item else ''}"
        )
        if cross:
            print(
                f"跨行拼接 {len(cross)}：{'，'.join((_mask(title) for title in cross))}"
            )
        print(f"结论：{'通过' if not value else '不通过'}")
    return 1 if value else 0


def _cmd_sanitize(
    files: list[Path], table_dir: Path, rules, words, write: bool, force: bool
) -> int:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = table_dir / "backup" / ("sanitize-" + stamp)
    total_rule = total_break = 0
    for file in files:
        if write and not force and _classify_path(file, Path.cwd()) == "expected":
            print(f"{file}：属源数据/归档/备份，拒写；确需改写加 --force")
            continue
        text = file.read_text(encoding="utf-8", errors="ignore")
        new, n_rule = _apply_rule_list(text, rules)
        new, n_break = _hard_break_all(new, words["A"])
        if new == text:
            print(f"{file}：无命中")
            continue
        if write:
            backup.mkdir(parents=True, exist_ok=True)
            shutil.copy2(file, backup / file.name)
            file.write_text(new, encoding="utf-8")
        total_rule += n_rule
        total_break += n_break
        print(
            f"{file}：规则 {n_rule} 处，硬断开 {n_break} 处{'' if write else '（未写入，加 --write）'}"
        )
    backup_note = (
        "；原件备份在 " + str(backup) if write and (total_rule or total_break) else ""
    )
    print(f"合计：规则 {total_rule} 处，硬断开 {total_break} 处{backup_note}")
    return 0


def _apply_rule_list(text: str, rules) -> tuple[str, int]:
    value = 0
    for src, dst in rules:
        count = text.count(src)
        if count:
            text = text.replace(src, dst)
            value += count
    return text, value


def _hard_break_all(text: str, tokens) -> tuple[str, int]:
    value = 0
    for tok in tokens:
        count = text.count(tok)
        if count:
            text = text.replace(tok, _mask(tok))
            value += count
    return text, value


def _emit(obj) -> None:
    data = json.dumps(obj, ensure_ascii=True).encode("ascii")
    buf = getattr(sys.stdout, "buffer", None)
    if buf is not None:
        buf.write(data)
        buf.flush()
    else:
        sys.stdout.write(data.decode("ascii"))
        sys.stdout.flush()


def _hook_log(table_dir: Path, msg: str) -> None:
    try:
        table_dir.mkdir(parents=True, exist_ok=True)
        with (table_dir / "hook.log").open("a", encoding="utf-8") as handle:
            handle.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except Exception:
        pass


def _cmd_hook(table_dir: Path, words) -> int:
    try:
        buf = getattr(sys.stdin, "buffer", None)
        raw = buf.read() if buf is not None else sys.stdin.read().encode("utf-8")
        record = json.loads(raw.decode("utf-8", "replace")) if raw.strip() else {}
        if not isinstance(record, dict):
            _emit({"continue": True})
            return 0
        prompt = record.get("prompt")
        text = prompt if isinstance(prompt, str) else ""
        if not text:
            _emit({"continue": True})
            return 0
        value = _find_tokens(text, words["A"])
        item = _find_tokens(text, words["B"])
        cross = _crossline_tokens(text, words["A"])
        sid = str(record.get("session_id") or "default")[:8]
        if value:
            names = "，".join(sorted({_mask(title) for title, _ in value}))
            _hook_log(table_dir, f"BLOCK {sid} {len(value)} hit={names}")
            _emit(
                {
                    "decision": "block",
                    "reason": (
                        f"提示词含上游会整句拦截的词（A 级 {len(value)} 处：{names}）。"
                        "这类命中会让整次请求 500 且不重试，"
                        "会话随之中断。把这几处改成断开写法或换词后重发，不要原样重试。"
                    ),
                }
            )
            return 0
        if item or cross:
            names = "，".join(
                sorted(
                    {_mask(title) for title, _ in item}
                    | {_mask(title) for title in cross}
                )
            )
            _hook_log(table_dir, f"WARN {sid} b={len(item)} cross={len(cross)}")
            _emit(
                {
                    "continue": True,
                    "hookSpecificOutput": {
                        "hookEventName": "UserPromptSubmit",
                        "additionalContext": (
                            f"提示词含 B 级候选词（未实测触发，共 {len(item) + len(cross)} 处：{names}）。"
                            "可以继续；若上游返回 500，先怀疑这几处。"
                        ),
                    },
                }
            )
            return 0
        _emit({"continue": True})
        return 0
    except Exception as error:
        _hook_log(table_dir, f"ERROR {type(error).__name__}")
        _emit({"continue": True})
        return 0


def _cmd_install_hook() -> int:
    codex_home = Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex"))
    hooks_file = codex_home / "hooks.json"
    scan_py = Path(__file__).resolve()
    cmd = f'"{sys.executable}" -X utf8 "{scan_py}" --hook'
    if hooks_file.exists():
        data = json.loads(hooks_file.read_text(encoding="utf-8"))
    else:
        data = {"hooks": {}}
    hooks = data.setdefault("hooks", {})
    groups = hooks.setdefault("UserPromptSubmit", [])
    for group in groups:
        for record in group.get("hooks", []):
            if "sensitive_scan" in str(record.get("command", "")):
                record["command"] = cmd
                record["commandWindows"] = cmd
                hooks_file.write_text(
                    json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                print("钩子已存在，命令已更新为当前路径。")
                return 0
    groups.append(
        {
            "hooks": [
                {
                    "type": "command",
                    "command": cmd,
                    "commandWindows": cmd,
                    "timeout": 30,
                    "statusMessage": "sensitive-word guard",
                }
            ]
        }
    )
    if hooks_file.exists():
        bdir = codex_home / "hooks" / "backup"
        bdir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(
            hooks_file, bdir / ("hooks.json." + time.strftime("%Y%m%d-%H%M%S") + ".bak")
        )
    hooks_file.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"已写入 {hooks_file}")
    print(f"命令：{cmd}")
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

    table_dir = (args.table_dir or _default_table_dir()).expanduser()
    words = _load_words(table_dir)
    rules = _load_rules(table_dir)

    if args.install_hook:
        return _cmd_install_hook()
    if args.hook:
        return _cmd_hook(table_dir, words)
    if args.tables:
        return _cmd_tables(table_dir, words, rules, args.json)
    exts = set()
    if args.ext:
        exts = {
            ("." + x.strip().lstrip(".")).lower()
            for x in args.ext.split(",")
            if x.strip()
        }
    if args.sanitize:
        return _cmd_sanitize(
            args.sanitize, table_dir, rules, words, args.write, args.force
        )
    if args.word:
        return _cmd_word(args.word, Path(args.root), table_dir, words, args.json)
    if args.text is not None:
        return _cmd_text(args.text, table_dir, words, args.json)
    if args.stdin:
        buf = getattr(sys.stdin, "buffer", None)
        raw = buf.read() if buf is not None else sys.stdin.read().encode("utf-8")
        return _cmd_text(raw.decode("utf-8", "replace"), table_dir, words, args.json)
    if args.audit is not None:
        return _cmd_audit(Path(args.audit), table_dir, words, exts, args.json)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
