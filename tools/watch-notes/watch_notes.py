#!/usr/bin/env python3
"""watch_notes.py — 笔记目录监测与显式 Git 维护。

监测只读取笔记仓库状态。通过 --sync --once --path 显式提交指定路径。
通过 --prune-history 独立预览本地历史维护，--expect-head 确认后执行。
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

_TOOL_DIR = Path(__file__).resolve().parent  # <程序目录>/tools/watch-notes/
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app_paths  # noqa: E402
from app_paths import workspace as _workspace  # noqa: E402 —— 路径见 app_paths

_WORKSPACE = _workspace()  # 工作区根
_NOTES_ROOT = _WORKSPACE / "Learning/LaTeXNotes"

STATE_DIR = app_paths.data_dir("watch_notes", ensure=True) / "_state"
_LOG_DIR = app_paths.data_dir("watch_notes", ensure=True) / "_logs"

_DEFAULT_INTERVAL = 300  # 检测间隔（秒）
_DEFAULT_KEEP = 20  # 历史保留条数上限
_MIN_INTERVAL = 10  # 下限：再小就是空转，每次都跑 git 只会把 CPU 打满
_GIT_TIMEOUT = 60

_GIT_CANDIDATES = (
    r"C:\Program Files\Git\cmd\git.exe",
    r"C:\Program Files (x86)\Git\cmd\git.exe",
)


def _utf8_streams():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _sanitize(text, limit=600):
    if not text:
        return ""
    text = re.sub(r"//[^/@\s]*@", "//***@", text)
    text = text.replace("\\", "/")
    return text[:limit]


def _resolve_git():
    for item in _GIT_CANDIDATES:
        if os.path.isfile(item):
            return item
    return shutil.which("git") or "git"


_GIT_EXE = _resolve_git()


def _log(log_path, msg, level="INFO"):
    line = (
        f"[{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}]"
        f"[{os.getpid()}][{level}] {msg}"
    )
    try:
        print(line, flush=True)
    except Exception:
        pass
    if log_path:
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with open(
                log_path, "a", encoding="utf-8", errors="replace", newline=""
            ) as handle:
                handle.write(line + "\n")
        except Exception:
            pass


def _git(repo, *args, timeout=None, extra_env=None, input_text=None):
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_SSH_COMMAND"] = (
        "ssh -o BatchMode=yes -o ConnectTimeout=15 "
        "-o ServerAliveInterval=10 -o ServerAliveCountMax=2"
    )
    py_dir = os.path.dirname(sys.executable)
    if py_dir:
        env["PATH"] = py_dir + os.pathsep + env.get("PATH", "")
    if extra_env:
        env.update(extra_env)
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    cmd = [_GIT_EXE] + list(args)
    try:
        input_options = (
            {"stdin": subprocess.DEVNULL}
            if input_text is None
            else {"input": input_text}
        )
        return subprocess.run(
            cmd,
            cwd=str(repo),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_GIT_TIMEOUT if timeout is None else timeout,
            env=env,
            **input_options,
            **kwargs,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return subprocess.CompletedProcess(
            args=cmd, returncode=-1, stdout="", stderr=str(exc)
        )


def _current_branch(repo):
    record = _git(repo, "symbolic-ref", "--short", "HEAD")
    if record.returncode != 0:
        return None
    return record.stdout.strip() or None


def _verify_repo(repo):
    """返回（状态，描述）：0 通过，1 配置不符，2 瞬时故障。"""
    if not os.path.isdir(str(repo)):
        return 1, "目录不存在"
    record = _git(repo, "rev-parse", "--show-toplevel")
    if record.returncode != 0:
        if record.returncode == -1:
            return 2, "git 暂时不可用"
        return 1, "不是 git 仓库: " + _sanitize(record.stderr)
    top = os.path.normcase(os.path.realpath(record.stdout.strip()))
    want = os.path.normcase(os.path.realpath(str(repo)))
    if top != want:
        return 1, f"不是仓库根目录（实际根为 {_sanitize(top)}）"
    if _current_branch(repo) is None:
        return 1, "HEAD 处于游离状态"
    return 0, ""


def status_text(repo):
    record = _git(repo, "--no-optional-locks", "status", "--porcelain")
    if record.returncode != 0:
        return None
    return record.stdout


def _sync(repo, paths, do_push=True):
    """显式提交所选路径。返回 (changed, ok, msg)。"""
    st = status_text(repo)
    if st is None:
        return False, False, "git status 失败"
    if not st.strip():
        return False, True, "无改动"

    if not paths:
        return False, False, "需要显式指定 --path。"
    commit = _TOOL_DIR.parent / "commit" / "commit.py"
    args = [
        sys.executable,
        "-X",
        "utf8",
        str(commit),
        "chore(content): 同步所选笔记",
        "--repo",
        str(repo),
        "-y",
    ]
    if not do_push:
        args.append("--local")
    for path in paths:
        args.extend(("--path", path))
    try:
        result = subprocess.run(args, cwd=repo, stdin=subprocess.DEVNULL)
    except OSError:
        return False, False, "无法启动统一提交工具。"
    return True, result.returncode == 0, "同步命令已结束。"


def prune_to(repo, keep, expect_head=None):
    """预览或裁剪本地第一父链，保留原历史引用和当前文件。"""
    branch = _current_branch(repo)
    if not branch:
        return False, "无法确定当前分支"
    branch_ref = "refs/heads/" + branch
    record = _git(repo, "rev-list", "--first-parent", "--reverse", "HEAD")
    if record.returncode != 0:
        return False, "无法读取历史: " + _sanitize(record.stderr)
    commits = record.stdout.split()
    total = len(commits)
    if total <= keep:
        return True, f"历史 {total} 条，未超过上限 {keep}"

    old_head = commits[-1]
    if expect_head is None:
        return (
            True,
            f"预览 {branch}：{total} → {keep} 条。确认本地裁剪时指定 --expect-head {old_head}",
        )
    if expect_head != old_head or status_text(repo) != "":
        return False, "当前提交或工作区状态已变化，请重新预览。"
    kept = commits[-keep:]
    parent = None
    rebuilt = None
    for sha in kept:
        tree = _git(repo, "rev-parse", sha + "^{tree}")
        meta = _git(
            repo,
            "log",
            "-1",
            "--date=raw",
            "--format=%an%x00%ae%x00%ad%x00%cn%x00%ce%x00%cd",
            sha,
        )
        msg = _git(repo, "log", "-1", "--format=%B", sha)
        if tree.returncode != 0 or meta.returncode != 0 or msg.returncode != 0:
            return False, "读取提交失败: " + sha[:8]
        fields = meta.stdout.rstrip("\n").split("\x00")
        if len(fields) < 6:
            return False, "提交信息格式异常: " + sha[:8]
        env = {
            "GIT_AUTHOR_NAME": fields[0],
            "GIT_AUTHOR_EMAIL": fields[1],
            "GIT_AUTHOR_DATE": fields[2],
            "GIT_COMMITTER_NAME": fields[3],
            "GIT_COMMITTER_EMAIL": fields[4],
            "GIT_COMMITTER_DATE": fields[5],
        }
        args = ["commit-tree", tree.stdout.strip()]
        if parent:
            args += ["-p", parent]
        new = _git(repo, *args, "-m", msg.stdout.rstrip("\n"), extra_env=env)
        if new.returncode != 0 or not new.stdout.strip():
            return False, "commit-tree 失败: " + _sanitize(new.stderr)
        rebuilt = new.stdout.strip()
        parent = rebuilt

    if _current_branch(repo) != branch or status_text(repo) != "":
        return False, "重建提交期间分支或工作区发生变化，引用保持原样。"
    old_tree = _git(repo, "rev-parse", old_head + "^{tree}")
    new_tree = _git(repo, "rev-parse", rebuilt + "^{tree}")
    if old_tree.returncode or new_tree.returncode or old_tree.stdout != new_tree.stdout:
        return False, "重建后的树与原树不同，引用保持原样。"
    backup = "refs/workingtools/history-backups/" + old_head
    existing = _git(repo, "rev-parse", "--verify", backup)
    operation = "verify" if existing.returncode == 0 else "create"
    transaction = f"{operation} {backup}\0{old_head}\0update {branch_ref}\0{rebuilt}\0{old_head}\0"
    record = _git(repo, "update-ref", "--stdin", "-z", input_text=transaction)
    if record.returncode != 0:
        return False, "更新分支及备份引用失败: " + _sanitize(record.stderr)
    return True, f"本地历史已裁剪 {total} → {keep} 条。原历史引用 {backup}"


def _dir_key(path):
    return hashlib.sha256(
        os.path.normcase(os.path.realpath(str(path))).encode("utf-8")
    ).hexdigest()[:12]


def _state_path_for(repo):
    return STATE_DIR / f"watch-{_dir_key(repo)}.json"


def _log_path_for(repo):
    return _LOG_DIR / f"watch-{_dir_key(repo)}.log"


def _clear_logs(repo):
    """删掉这个仓库的监测日志（含 watch-fatal.log）。

    只删日志：状态文件留着，历史裁剪的进度不受影响。
    日志按「打开-写-关闭」
    追加，所以在另一个进程正跑着监测时删也不会失败 ——
    它下次写会重新建文件。
    输出走 log(None, ...)：不写回日志文件（正在删它），
    但保持同一种行格式，
    面板的日志表能直接解析出这几条。
    """
    targets = [_log_path_for(repo), _LOG_DIR / "watch-fatal.log"]
    removed = 0
    for path in targets:
        try:
            size = path.stat().st_size
        except OSError:
            continue
        try:
            path.unlink()
        except OSError as exc:
            _log(None, f"删除失败 {path.name}：{exc}", "ERROR")
            continue
        removed += 1
        _log(None, f"已删除 {path.name}（{size} 字节）")
    if not removed:
        _log(None, f"没有可删的日志：{_LOG_DIR}")
    return 0


def _load_state(path, fresh):
    if fresh:
        try:
            path.unlink()
        except OSError:
            pass
        return {"cycles": 0, "last_prune_ts": 0.0, "last_commit": ""}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            raise ValueError("not a dict")
        return {
            "cycles": int(data.get("cycles", 0)),
            "last_prune_ts": float(data.get("last_prune_ts", 0)),
            "last_commit": str(data.get("last_commit", "")),
        }
    except (OSError, ValueError):
        return {"cycles": 0, "last_prune_ts": 0.0, "last_commit": ""}


def _save_state(path, state):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        with open(tmp, "w", encoding="utf-8", newline="") as handle:
            json.dump(state, handle, ensure_ascii=False, indent=2)
        os.replace(str(tmp), str(path))
        return True
    except OSError:
        return False


def _acquire_lock(repo):
    lock_path = STATE_DIR / f"watch-{_dir_key(repo)}.lock"
    if os.name != "nt":
        return True, None
    try:
        import msvcrt

        STATE_DIR.mkdir(parents=True, exist_ok=True)
        fh = open(lock_path, "r+") if lock_path.exists() else open(lock_path, "w+")
        if lock_path.stat().st_size == 0:
            fh.write("0")
            fh.flush()
            fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        return True, fh
    except OSError:
        return False, None


def _list_repos():
    """列出 Learning/LaTeXNotes 下的 git 仓库。"""
    repos = []
    if _NOTES_ROOT.is_dir():
        for path in sorted(_NOTES_ROOT.iterdir()):
            if path.is_dir() and (path / ".git").exists():
                repos.append(path)
    return repos


def _resolve_repo(arg):
    """--dir 既可为绝对路径，也可为 Learning/LaTeXNotes 下的仓库名。"""
    path = Path(arg)
    if path.is_absolute():
        return path
    candidate = _NOTES_ROOT / arg
    if candidate.is_dir():
        return candidate
    return Path(arg).resolve()


def run_loop(repo, interval, fresh, once, lg):
    sp = _state_path_for(repo)
    ok, _lock = _acquire_lock(repo)
    if not ok:
        _log(lg, f"已有实例在监测 {repo}，退出", "ERROR")
        return 1
    try:
        return _watch_status(repo, interval, fresh, once, lg, sp)
    finally:
        if _lock is not None:
            _lock.close()


def _watch_status(repo, interval, fresh, once, lg, sp):
    state = _load_state(sp, fresh)
    cycle = state["cycles"]
    _log(
        lg,
        f"启动只读监测 dir={repo} interval={interval}s cycles={cycle} fresh={fresh}",
    )

    status, msg = _verify_repo(repo)
    if status != 0:
        _log(lg, f"仓库校验失败: {msg}（等待重试）", "ERROR")

    previous = None
    last_ok = False
    while True:
        if status == 0:
            try:
                st = status_text(repo)
                last_ok = st is not None
                if st is None:
                    _log(lg, "无法读取工作区状态", "ERROR")
                elif st != previous or once:
                    _log(lg, f"当前 {len(st.splitlines())} 项改动。")
                    previous = st
                record = _git(repo, "rev-parse", "--short", "HEAD")
                state["last_commit"] = (
                    record.stdout.strip() if record.returncode == 0 else ""
                )
                cycle += 1
                state["cycles"] = cycle
                if not _save_state(sp, state):
                    _log(lg, "监测状态未保存", "WARN")
            except Exception:
                last_ok = False
                _log(lg, f"本轮异常:\n{traceback.format_exc()}", "ERROR")
        else:
            status, msg = _verify_repo(repo)
            if status != 0:
                _log(lg, f"仓库仍不可用: {msg}", "WARN")

        if once:
            break
        try:
            time.sleep(interval)
        except KeyboardInterrupt:
            _log(lg, f"收到中断，状态已保存（cycles={cycle}）")
            break

    _log(
        lg,
        f"进程退出 cycles={cycle} last_commit={state.get('last_commit', '')}",
    )
    return 0 if last_ok else 1


def _interactive():
    """交互面板：选仓库、设间隔、启动。"""
    repos = _list_repos()
    if not repos:
        print(f"  Learning/LaTeXNotes 下未找到 git 仓库：{_NOTES_ROOT}")
        return 1

    print("=" * 60)
    print("  笔记目录监测（只读仓库状态）")
    print("=" * 60)
    print(f"  笔记根：{_NOTES_ROOT}")
    print("-" * 60)
    for i, item in enumerate(repos, 1):
        print(f"  {i:>2}. {item.name}")
    print("   0. 退出")
    print("-" * 60)

    try:
        sel = input("\n  选择: ").strip()
    except (EOFError, KeyboardInterrupt):
        return 0
    if not sel or sel == "0":
        return 0
    if not sel.isdigit() or not (1 <= int(sel) <= len(repos)):
        print("  无效选择")
        return 1
    repo = repos[int(sel) - 1]

    def ask_int(prompt, default, floor=_MIN_INTERVAL):
        try:
            raw = input(prompt).strip()
        except (EOFError, KeyboardInterrupt):
            return default
        if not raw:
            return default
        try:
            value = int(raw)
            return max(floor, value) if value > 0 else default
        except ValueError:
            return default

    interval = ask_int(
        f"  检测间隔（秒，默认 {_DEFAULT_INTERVAL}）: ", _DEFAULT_INTERVAL
    )
    try:
        fresh_raw = input("  从头开始（丢弃上次状态）？(y/N): ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        fresh_raw = ""
    fresh = fresh_raw in ("y", "yes")

    print(f"\n  开始监测 {repo.name}（Ctrl+C 停止）\n")
    return run_loop(repo, interval, fresh, False, _log_path_for(repo))


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="只读笔记目录监测与显式 Git 维护",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--dir", help="监测目录（绝对路径或 Learning/LaTeXNotes 下仓库名）"
    )
    parser.add_argument("--list", action="store_true", help="列出可监测仓库后退出")
    parser.add_argument(
        "--interval",
        type=int,
        default=_DEFAULT_INTERVAL,
        help=f"检测间隔秒数（默认 %(default)s，最少 {_MIN_INTERVAL}）",
    )
    parser.add_argument("--prune-interval", type=int, help=argparse.SUPPRESS)
    parser.add_argument(
        "--keep",
        type=int,
        default=_DEFAULT_KEEP,
        help="历史保留条数（默认 %(default)s，最少 1）",
    )
    parser.add_argument("--fresh", action="store_true", help="忽略上次状态，重新开始")
    parser.add_argument(
        "--clear-logs",
        action="store_true",
        help="删掉该仓库的监测日志后退出（不动状态与 git 历史）",
    )
    parser.add_argument("--once", action="store_true", help="只跑一轮后退出")
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--sync", action="store_true", help="配合 --once 和 --path 显式同步"
    )
    action.add_argument(
        "--prune-history", action="store_true", help="独立预览本地历史裁剪"
    )
    parser.add_argument("--expect-head", help="确认预览中的完整 HEAD 并执行本地裁剪")
    parser.add_argument(
        "--path", action="append", default=[], help="同步范围，仓库根相对路径，可重复"
    )
    parser.add_argument("--no-push", action="store_true", help="显式同步时只提交到本地")
    return parser.parse_args(argv)


def main(argv=None):
    _utf8_streams()
    args = _parse_args(argv)

    if (args.sync or args.prune_history) and (
        not args.dir or args.list or args.clear_logs
    ):
        print("显式 Git 操作须单独提供 --dir。")
        return 1
    if (args.expect_head and not args.prune_history) or (args.path and not args.sync):
        print("请将 --expect-head 用于历史裁剪，将 --path 用于显式同步。")
        return 1
    if args.sync and (not args.once or not args.path):
        print("显式同步须提供 --once 和至少一个 --path。")
        return 1

    if args.list:
        repos = _list_repos()
        if not repos:
            print(f"Learning/LaTeXNotes 下未找到 git 仓库：{_NOTES_ROOT}")
            return 1
        for item in repos:
            print(item.name)
        return 0

    if not args.dir:
        return _interactive()

    repo = _resolve_repo(args.dir)
    if args.clear_logs:
        return _clear_logs(repo)
    if args.sync or args.prune_history:
        status, message = _verify_repo(repo)
        if status:
            print(message)
            return 1
        if args.sync:
            _, ok, message = _sync(repo, args.path, do_push=not args.no_push)
        else:
            if args.keep < 1:
                print("--keep 至少为 1。")
                return 1
            ok, message = prune_to(repo, args.keep, args.expect_head)
        print(message)
        return 0 if ok else 1
    interval = max(_MIN_INTERVAL, args.interval)
    if interval != args.interval:
        print(f"  间隔过小，已按 {_MIN_INTERVAL} 秒起算（再小就是空转）")
    return run_loop(repo, interval, args.fresh, args.once, _log_path_for(repo))


if __name__ == "__main__":
    try:
        _code = main() or 0
    except KeyboardInterrupt:
        _code = 0
    except BaseException:
        # SystemExit 不在此列（它不会被 Exception 捕获，也不会走到这里，
        # 因为 sys.exit 已移出 try）；这里只兜真正的异常
        try:
            _LOG_DIR.mkdir(parents=True, exist_ok=True)
            with open(
                _LOG_DIR / "watch-fatal.log",
                "a",
                encoding="utf-8",
                errors="replace",
                newline="",
            ) as _handle:
                _handle.write(
                    f"[{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] FATAL\n"
                    f"{traceback.format_exc()}\n"
                )
        except Exception:
            pass
        raise
    sys.exit(_code)
