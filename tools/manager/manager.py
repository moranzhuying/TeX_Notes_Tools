#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
manager.py — 笔记工作区管理面板

用于在新环境中准备 Git 环境、配置远程账户，并统一管理笔记根目录下
各子文件夹的仓库（查看状态、独立批量提交或推送、本地初始化）。

用法：
    python manager.py          # 进入交互式面板
    python manager.py --help   # 显示用法

配置保存在脚本同目录的 manager.conf。
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

#: 启动外部命令时不弹控制台窗口（GUI 子系统程序调控制台程序会弹黑窗）
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


CONF_NAME = "manager.conf"

# 批量提交时「回车」采用的默认提交说明，与 commit.py 的取值保持一致
DEFAULT_MSG = "chore(content): 更新笔记"

# 本脚本在 <WorkingTools>/manager/ 下，向上两级即工作区根
TOOL_DIR = Path(__file__).resolve().parent        # <程序目录>/tools/manager/
TOOLS_DIR = TOOL_DIR.parent                       # <程序目录>/tools/
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app_paths  # noqa: E402
from app_paths import workspace as _workspace  # noqa: E402 —— 路径见 app_paths
from repository_status import describe, has_git_entry, repository_candidates  # noqa: E402

WORKSPACE = _workspace()                         # 工作区根

PANEL = """==============================================================
  笔记工作区管理面板
==============================================================
  笔记根目录：{root}
  已识别仓库：{n_repo} 个 / 子文件夹 {n_dir} 个
  远程账户　：{account}
--------------------------------------------------------------
  1. 设置笔记根目录（扫描子文件夹，识别仓库）
  2. 显示各仓库状态（远程 / 分支 / 改动数 / 领先落后）
  3. 批量本地提交或推送（预览所选仓库后确认）
  4. 初始化所选目录的本地仓库
  0. 退出
--------------------------------------------------------------
  可多选，用英文逗号分隔（如 1,3）
"""

GITIGNORE = """# ===== LaTeX 编译中间产物 =====
*.aux
*.log
*.out
*.toc
*.lof
*.lot
*.fls
*.fdb_latexmk
*.synctex.gz
*.synctex
*.bbl
*.blg
*.nav
*.snm
*.vrb
*.idx
*.ind
*.ilg
*.xdv
*.run.xml
*-blx.bib

# ===== 编译输出 PDF =====
/main.pdf

# ===== 备份文件 =====
*.bak
*.bak-*
*.old

# ===== 编辑器与系统文件 =====
.DS_Store
Thumbs.db
desktop.ini
*.swp
*~

# ===== 工具配置 =====
.cwl_source
symbols.conf
symbols_extract.json
notes_tree.json
manager.conf
"""

GITATTRIBUTES = """# 统一使用 LF 换行符，避免 Windows 编辑后产生全文件差异
* text=auto eol=lf

# 明确声明二进制文件
*.pdf binary
*.synctex.gz binary
*.png binary
*.jpg binary
*.jpeg binary
*.gif binary
"""

# ---------------------------------------------------------------- 基础


def run(cmd, cwd=None, timeout=120):
    """执行外部命令，返回 (是否成功, 标准输出, 标准错误)。"""
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout,
                           creationflags=NO_WINDOW)
        return r.returncode == 0, r.stdout.strip(), r.stderr.strip()
    except FileNotFoundError as e:
        # cwd 不存在时也会抛 FileNotFoundError，别一律报成「未找到命令」
        return False, "", f"路径或命令不存在：{e.filename or cmd[0]}"
    except subprocess.TimeoutExpired:
        return False, "", "命令超时"


def git(args, cwd=None):
    return run(["git"] + args, cwd=cwd)


def clear():
    """清屏，使画面只保留当前选项的内容。"""
    try:
        os.system("cls" if os.name == "nt" else "clear")
    except Exception:
        print("\n" * 40)


def pause():
    print()
    try:
        input("按回车返回面板…")
    except EOFError:
        pass


def load_conf():
    d = {"root": "", "account": ""}
    p = app_paths.conf_file("manager", CONF_NAME, ensure=True)
    if p.is_file():
        try:
            text = p.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            try:
                text = p.read_text(encoding="gbk")
            except (OSError, UnicodeDecodeError):
                text = ""
        for line in text.splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                d[k.strip().lstrip("\ufeff")] = v.strip()
    return d


def save_conf(d):
    p = app_paths.conf_file("manager", CONF_NAME, ensure=True)
    with open(p, "w", encoding="utf-8", newline="") as f:
        for k, v in d.items():
            f.write(f"{k} = {v}\n")


def subdirs(root):
    """根目录下的子文件夹（忽略隐藏目录与常见非仓库目录）。"""
    if not root or not Path(root).is_dir():
        return []
    out = []
    for e in sorted(Path(root).iterdir()):
        if not e.is_dir() or e.name.startswith(".") or e.name.startswith("_"):
            continue
        out.append(e)
    return out


def repos(root):
    return repository_candidates(Path(root)) if root else []


def zone_repos(zpath):
    """区域内的仓库列表。

    除了「其下有 .git 的子目录」，还要看**该目录自身**是不是仓库 ——
    工具区（WorkingTools/）本身就是仓库，没有夹一层子目录。
    """
    return repository_candidates(zpath, include_self=True)


def zones(cfg):
    """列出所有「区域」：[(区域名, 路径), ...]

    笔记区取 manager.conf 的 root；工作区下的其它目录若其子目录里有 git 仓库，
    也算一个区域（模板区、工具区）。这样状态总览与批量提交就能覆盖整个工作区，
    而不只是笔记区。
    """
    out = []
    notes = cfg.get("root", "")
    notes_p = Path(notes) if notes else WORKSPACE / "Learning/LaTeXNotes"
    if notes_p.is_dir():
        out.append(("笔记区", notes_p))
    templates = WORKSPACE / "Learning/LaTeXTemplate"
    if templates.is_dir():
        out.append(("模板区", templates))

    if not WORKSPACE.is_dir():
        return out
    for e in sorted(WORKSPACE.iterdir()):
        if not e.is_dir() or e.name.startswith(".") or e.name.startswith("_"):
            continue
        if e == notes_p or e == templates:
            continue
        if e == app_paths.APP_DIR or e == WORKSPACE / "WorkingTools":
            out.append(("工具区", e))
            continue
        try:
            has_repo = any(sub.is_dir() and has_git_entry(sub) for sub in e.iterdir())
        except OSError:
            has_repo = False
        if has_repo:
            out.append((e.name, e))
    return out


# ---------------------------------------------------------------- 功能


def set_root(cfg, new_root=None, account=None):
    """设置笔记根目录。

    new_root / account 为 None 时走交互提问；给了值就用给定值，
    供图形面板直接调用（面板里没有标准输入可提问）。
    """
    print("【一】设置笔记根目录\n")
    print(f"  当前：{cfg.get('root') or '（未设置）'}\n")
    if new_root is None:
        new = input("新的根目录（回车保持不变）：").strip().strip('"')
    else:
        new = str(new_root).strip().strip('"')
    if not new:
        print("  未作改动。")
        return cfg
    if not Path(new).is_dir():
        print(f"  ✗ 目录不存在：{new}")
        return cfg
    cfg["root"] = new
    save_conf(cfg)
    ds = subdirs(new)
    rs = [d for d in ds if (d / ".git").is_dir()]
    print(f"  ✓ 已设为 {new}")
    print(f"    子文件夹 {len(ds)} 个，其中 git 仓库 {len(rs)} 个")

    if account is None:
        acct = input("\n  远程账户名（如 GitHub 用户名，回车保持不变）：").strip()
    else:
        acct = str(account).strip()
    if acct:
        cfg["account"] = acct
        save_conf(cfg)
        print(f"  ✓ 远程账户设为 {acct}")
    return cfg


def show_status(cfg):
    print("【二】各仓库状态\n")
    zs = zones(cfg)
    if not zs:
        print("  ✗ 没有找到任何区域（请先用选项 1 设置笔记根目录）。")
        return 1

    total = failures = 0
    for zname, zpath in zs:
        rs = zone_repos(zpath)
        print(f"  【{zname}】{zpath}")
        if not rs:
            print("    （没有 git 仓库）\n")
            continue
        print(f"    {'文件夹':<34} {'分支':<8} {'改动':>4} {'领先/落后':>10}  上游（本地跟踪引用）")
        print("    " + "-" * 84)
        for d in rs:
            snapshot = describe(d)
            if snapshot["status"] in {"unreadable", "not-repository"}:
                failures += 1
            branch = snapshot["branch"] or "—"
            dirty = snapshot["changed_count"] if snapshot["dirty"] is not None else "?"
            ahead, behind = snapshot["ahead"], snapshot["behind"]
            tracking = f"{ahead}/{behind}" if ahead is not None else "—"
            upstream = snapshot["upstream"] or ("无上游" if snapshot["sync_status"] == "no-upstream" else "—")
            mark = "✓" if snapshot["status"] == "clean" and snapshot["sync_status"] == "in-sync" else ""
            explanation = snapshot["diagnostic"] or mark
            print(f"    {d.name:<34} {branch:<8} {dirty:>4} {tracking:>9}  {upstream} {explanation}")
        total += len(rs)
        print()

    print(f"  合计 {total} 个仓库")
    return int(bool(failures) or not total)
def selected_indices(selection, total):
    parts = selection.strip().lower().replace("，", ",")
    if parts in {"", "0"}:
        return []
    if parts in {"all", "a"}:
        return list(range(total))
    values = [part.strip() for part in parts.split(",")]
    if any(not part.isascii() or not part.isdecimal() or not 1 <= int(part) <= total
           for part in values):
        raise ValueError("编号必须位于列表内，请使用逗号分隔。")
    return list(dict.fromkeys(int(part) - 1 for part in values))


def pick_repos(cfg, selection=None):
    """让用户选择要操作的仓库（跨所有区域）；返回选中的目录列表。"""
    items = []
    for zname, zpath in zones(cfg):
        for d in zone_repos(zpath):
            if all(candidate.resolve() != d.resolve() for _, candidate in items):
                items.append((zname, d))

    if not items:
        print("  没有符合条件的仓库。")
        return []

    print("  可操作的仓库：")
    cur = None
    for i, (zname, d) in enumerate(items, 1):
        if zname != cur:
            print(f"    [{zname}]")
            cur = zname
        items_count = describe(d)["changed_count"]
        n = items_count if items_count is not None else "?"
        print(f"    {i:>2}. {d.name:<38} {n} 项改动")

    if selection is None:
        selection = input("\n  输入编号（逗号分隔，all 全选，回车取消）：").strip()
    return [items[index][1] for index in selected_indices(selection, len(items))]


def commit_push_all(cfg, msg=None, only_push=None, selection=None, execute=None):
    """预览或执行批量本地提交、批量推送。"""
    print("【三】批量提交或推送\n")

    if msg is None:
        msg = input(f"  统一提交说明（回车＝「{DEFAULT_MSG}」）：").strip() or DEFAULT_MSG
    else:
        msg = str(msg).strip() or DEFAULT_MSG
    if only_push is None:
        only_push = input("  只推送、不提交？[y/N] ").strip().lower() in ("y", "yes")
    else:
        only_push = bool(only_push)

    try:
        targets = pick_repos(cfg, selection)
    except ValueError as error:
        print(f"  ✗ {error}")
        return 1
    if not targets:
        return 0
    script = Path(__file__).resolve().parent.parent / "commit" / "commit.py"
    commands = []
    for d in targets:
        args = [sys.executable, "-X", "utf8", str(script), "--repo", str(d)]
        args.extend(["--push-only"] if only_push else ["--local", msg])
        print(f"  ▶ {d.resolve()}", flush=True)
        if subprocess.run([*args, "--dry-run"], stdin=subprocess.DEVNULL).returncode:
            print("  ✗ 预览失败，未执行本批操作。")
            return 1
        commands.append(args)

    if execute is None:
        execute = input("\n  执行以上范围？[y/N] ").strip().lower() in {"y", "yes"}
    if not execute:
        print("  预览完成。")
        return 0
    failed = []
    for d, args in zip(targets, commands):
        if subprocess.run([*args, "-y"], stdin=subprocess.DEVNULL).returncode:
            failed.append(d.name)
            break
    if failed:
        print(f"  批处理在 {failed[0]} 处停止。请核对该项及已处理仓库的结果。")
        return 1
    return 0


def create_repo(cfg, selection=None, account=None):
    """初始化明确选择的本地仓库。旧 account 参数不影响初始化。"""
    print("【四】初始化本地仓库\n")
    root = cfg.get("root")
    if not root or not Path(root).is_dir():
        print("  ✗ 尚未设置有效的笔记根目录。")
        return 1
    root_path = Path(root).resolve()
    skip = {name.strip() for name in cfg.get("ignore", "").replace("，", ",").split(",")}
    candidates = [d for d in subdirs(root_path)
                  if d.resolve() == d and not d.is_symlink()
                  and not has_git_entry(d) and d.name not in skip and "rchieved" not in d.name]
    if not candidates:
        print("  没有需要初始化的子目录。")
        return 0
    for index, d in enumerate(candidates, 1):
        print(f"    {index:>2}. {d.name}")
    if selection is None:
        selection = input("  输入编号（逗号分隔，all 全选，回车取消）：").strip()
    try:
        targets = [candidates[index] for index in selected_indices(selection, len(candidates))]
    except ValueError as error:
        print(f"  ✗ {error}")
        return 1
    failures = 0
    for d in targets:
        print(f"  ▶ {d}")
        if d.resolve() != d or d.is_symlink() or has_git_entry(d):
            print("    ✗ 目录状态已变化，请重新选择。")
            failures += 1
            continue
        if git(["rev-parse", "--is-inside-work-tree"], cwd=d)[0]:
            print("    ✗ 目录已属于 Git 工作树。")
            failures += 1
            continue
        ok, _, err = git(["init", "-b", "master"], cwd=d)
        if not ok:
            print(f"    ✗ git init 失败：{err[:120]}")
            failures += 1
            continue
        for name, content in ((".gitignore", GITIGNORE), (".gitattributes", GITATTRIBUTES)):
            try:
                with (d / name).open("x", encoding="utf-8", newline="") as stream:
                    stream.write(content)
                print(f"    已创建 {name}")
            except FileExistsError:
                print(f"    保留现有 {name}")
            except OSError as error:
                print(f"    ✗ 建仓后无法写入 {name}：{error}")
                failures += 1
        print("    已初始化本地仓库。首次提交和设置远程为独立操作。")
    return int(bool(failures))


# ---------------------------------------------------------------- 主循环


def parse_cli(argv):
    """解析非交互子命令（图形面板用）。没有子命令时各项皆为假。

    用 parse_known_args：面板传的额外参数不该让整个工具报错。
    """
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--status", action="store_true", help="显示各仓库状态")
    ap.add_argument("--commit-all", action="store_true", help="批量本地提交，使用 --push-only 独立推送")
    ap.add_argument("--push-only", action="store_true", help="只推送、不提交")
    ap.add_argument("--msg", help="统一提交说明")
    ap.add_argument("--create-repo", action="store_true", help="为未入库的文件夹建仓库")
    ap.add_argument("--selection", help="仓库编号（逗号分隔）或 all；留空取消")
    ap.add_argument("--yes", action="store_true", help="执行所选批处理，默认仅预览")
    ap.add_argument("--set-root", help="设置笔记根目录")
    ap.add_argument("--account", help="远程账户名")
    known, _unknown = ap.parse_known_args(argv)
    return known


def main():
    if "--help" in sys.argv or "-h" in sys.argv:
        print(__doc__)
        return 0

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    cfg = load_conf()

    # 非交互子命令：图形面板直接调，不再进交互面板
    cli = parse_cli(sys.argv[1:])
    if cli.status:
        return show_status(cfg)
    if cli.commit_all:
        return commit_push_all(cfg, msg=cli.msg or DEFAULT_MSG,
                               only_push=cli.push_only, selection=cli.selection or "",
                               execute=cli.yes)
    if cli.create_repo:
        return create_repo(cfg, selection=cli.selection or "", account=cli.account)
    if cli.set_root:
        set_root(cfg, new_root=cli.set_root, account=cli.account)
        return 0

    try:
        run_panel(cfg)
    except (EOFError, KeyboardInterrupt):
        print()                      # 输入被关掉 / Ctrl+C：安静退出，别抛栈
    print("  已退出。")
    return 0


def run_panel(cfg):
    while True:
        root = cfg.get("root", "")
        ds = subdirs(root) if root else []
        rs = [d for d in ds if (d / ".git").is_dir()] if ds else []
        clear()
        print(PANEL.format(root=root or "（未设置，请选 1）",
                           n_repo=len(rs), n_dir=len(ds),
                           account=cfg.get("account") or "（未设置）"))
        sel = input("  请输入选项：").strip()
        if not sel:
            continue
        choices = [s.strip() for s in sel.replace("，", ",").split(",")]
        if "0" in choices:
            return

        for c in choices:
            if c == "1":
                clear()
                cfg = set_root(cfg)
                pause()
            elif c == "2":
                clear()
                show_status(cfg)
                pause()
            elif c == "3":
                clear()
                commit_push_all(cfg)
                pause()
            elif c == "4":
                clear()
                create_repo(cfg)
                pause()


if __name__ == "__main__":
    sys.exit(main())
