#!/usr/bin/env python3
"""
commit.py — 一键提交脚本（Python 版，Windows 可直接运行）

提交信息遵循 Conventional Commits 1.0.0（标准九类）：
    <type>(<scope>): <祈使句描述>
    [空行 + 可选正文]

用法：
    python commit.py "feat(terms): 补入 12 条待终审条目"
    python commit.py "fix(content): 改正常数 3 的笔误" -y
    python commit.py "fix(content): 改正常数 3 的笔误" --dry-run
    python commit.py "fix(terms): 修正三条页码" --log
    python commit.py "docs(readme): 精简目录说明" --path README.md

    --log：把冒号后的描述写入 CHANGELOG.md 当天的日期小节，
      类别按 commit type 映射（feat→新增，fix→修复，其余→变更）；
      旧的 config/content 值仍被接受但不再改变分类。
    --no-lint 跳过提交信息格式校验（仅应急，不改写历史提交）。
    --path 可重复，只提交指定路径，其余改动留在工作区。
    推送走 SSH（GitHub 443 端口已配置）。
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

#: 启动外部命令时不弹控制台窗口（GUI 子系统程序调控制台程序会弹黑窗）
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


_DEFAULT_MSG = "chore(content): 更新笔记"

# 标准九类（Conventional Commits 1.0.0 + commitlint 常用集合的子集）
_ALLOWED_TYPES = (
    "build",
    "chore",
    "docs",
    "feat",
    "fix",
    "refactor",
    "revert",
    "style",
    "test",
)

# 标题：<type>(<scope>)!: <描述>，冒号必须是半角并跟一个空格；scope
# 为小写英文标识
_HEADER_RE = re.compile(
    r"^(build|chore|docs|feat|fix|refactor|revert|style|test)"
    r"(?:\(([a-z0-9][a-z0-9._/-]*)\))?(!)?: (\S.*)$"
)

# CHANGELOG 类别映射（Keep a Changelog 风格）
_CATEGORY_BY_TYPE = {"feat": "新增", "fix": "修复"}
_CATEGORY_ORDER = ["新增", "变更", "修复", "移除"]

# 兼容旧 --log 参数：只接受不报错，分类以 type 为准
_LEGACY_LOG_VALUES = {"config", "content", "auto"}


def _category_of(msg):
    """按 Conventional Commits 的 type 映射到 Keep a Changelog 类别。"""
    return _CATEGORY_BY_TYPE.get(_parse_message(msg)["type"], "变更")


_USAGE = """用法：python commit.py "<type>(<scope>): <描述>" [选项]

  type 取 feat / fix / docs / refactor / style / chore / build / test / revert 九类之一；
  scope 可选，小写英文，常用 terms / content / materials / docs / tex / tooling / toc / source。
  描述用中文祈使句，句末不加标点，整个标题不超过 72 字符；正文与标题之间空一行。

  选项
  -y              跳过提交前确认
  --dry-run       只显示将提交的文件与说明，不实际执行
  --log           同时把描述按 type 写入 CHANGELOG.md 当天日期小节（feat→新增，fix→修复，其余→变更）
  --path 路径     只提交指定路径，可重复
  --repo 路径     显式选择仓库根目录
  --local         只提交到本地，不推送
  --push-only     核查并推送当前分支至已配置的上游
  --no-lint       跳过提交信息格式校验（仅应急）
""" ""

_LINT_HELP = """提交信息格式（Conventional Commits 1.0.0）：
  <type>(<scope>): <描述>
  <空行>
  <可选正文：为什么改、边界>

  type：feat 新增内容或能力；fix 修正错误；docs 只动说明文档；
        refactor 重排不改语义；style 纯格式；chore 常规维护；
        build 编译与样式配置；test 测试与验收；revert 回退。
  scope：terms / content / materials / docs / tex / tooling / toc / source 等小写英文。
  描述：中文祈使句，句末不加标点，标题整体不超过 72 字符。
  示例：feat(terms): 补入 12 条待终审条目
        fix(content): 改正常数 3 的笔误
        docs(readme): 删除目录树并改指台账
        chore(terms): 合并重复键 8 组
  应急可用 --no-lint 跳过校验。"""


def git(args, *, errors="replace"):
    """执行 git 命令，返回（是否成功，标准输出，标准错误）。"""
    try:
        result = subprocess.run(
            ["git"] + args, capture_output=True, creationflags=_NO_WINDOW
        )
        out = result.stdout.decode("utf-8", errors).strip()
        err = result.stderr.decode("utf-8", errors).strip()
        return result.returncode == 0, out, err
    except FileNotFoundError:
        # 与 manager.run() / git_setup 一致：命令缺失时给中文提示，
        # 不抛栈
        return False, "", "未找到命令：git"


class _MessageError(ValueError):
    """提交说明不符合约定。"""


def _parse_message(msg):
    """解析并校验提交说明，返回 dict(type, scope, breaking, desc,
    body)。

    规则：首行为 <type>(<scope>)!: <描述>（冒号半角加空格，scope
    可省）；
    描述非空、不以标点结尾；整条首行不超过 72 字符；
    有正文时第二行必须为空行。
    """
    text = (msg or "").strip("\n")
    if not text.strip():
        raise _MessageError("提交说明为空")
    lines = text.splitlines()
    header = lines[0].rstrip()
    if len(header) > 72:
        raise _MessageError(f"标题 {len(header)} 字符，超过 72 字符上限")
    match = _HEADER_RE.match(header)
    if not match:
        raise _MessageError(
            "标题不符合 <type>(<scope>): <描述>，须用英文半角冒号加空格"
        )
    typ, scope, bang, desc = (
        match.group(1),
        match.group(2),
        match.group(3),
        match.group(4).strip(),
    )
    if not desc:
        raise _MessageError("冒号后缺少描述")
    if desc[-1] in "。.；;，,、":
        raise _MessageError("描述末尾不要加标点")
    if len(lines) > 1 and lines[1].strip() != "":
        raise _MessageError("标题与正文之间要空一行")
    body = "\n".join(lines[1:]).strip()
    return {
        "type": typ,
        "scope": scope or "",
        "breaking": bool(bang),
        "desc": desc,
        "body": body,
    }


def _lint_message(msg):
    """校验通过返回 (True, dict)，失败返回（False，原因）。"""
    try:
        return True, _parse_message(msg)
    except _MessageError as ex:
        return False, str(ex)


# 敏感信息检查
#
# 提交前把关：将要提交的新增内容里若出现本机路径或工作区专有词，
# 直接中止提交。
# 目的是让「别把本机信息推到公开仓库」从「靠记性」变成「靠机制」。
#
# 内置模式只放通用路径形态，本机词表交由项目扫描器处理。

_SENSITIVE_PATTERNS = (
    (r"[A-Za-z]:\\+Users\\+[^\\\s\"'）)，。]+", "Windows 用户目录路径"),
    (r"/(?:Users|home)/[A-Za-z0-9._-]{2,}", "Unix 用户目录路径"),
)


def _sensitive_scanner():
    for parent in Path(__file__).resolve().parents:
        for tool_root in (parent, parent / "WorkingTools" / "tools"):
            candidate = tool_root / "sensitive_scan" / "scan.py"
            if candidate.is_file():
                return candidate
    raise ValueError("未找到项目敏感信息扫描器，操作已停止。")


def scan_sensitive(revisions=None):
    """通过项目扫描器检查暂存区新增文本。失败时禁止继续。"""
    mode = ["diff", "--cached"] if revisions is None else ["log", "-p", "-m", revisions]
    try:
        ok, out, _ = git(
            [
                "-c",
                "core.quotepath=false",
                *mode,
                "--no-color",
                "--no-relative",
                "--no-ext-diff",
                "--no-textconv",
                "--unified=0",
                "--output-indicator-new=+",
                "--output-indicator-old=-",
                "--output-indicator-context= ",
            ],
            errors="strict",
        )
    except UnicodeError as exc:
        raise ValueError("无法按 UTF-8 读取待发布的差异，操作已停止。") from exc
    if not ok:
        raise ValueError("无法读取待发布的差异，操作已停止。")
    additions = []
    in_hunk = False
    for line in out.splitlines():
        if line.startswith("diff --git "):
            in_hunk = False
        elif line.startswith("@@"):
            in_hunk = True
        elif in_hunk and line.startswith("+"):
            additions.append(line[1:])
    return scan_sensitive_lines(additions)


def scan_sensitive_lines(lines):
    """检查调用者所选的文本行，只返回两类命中计数。"""
    lines = list(lines)
    table = Path(
        os.environ.get("SENSITIVE_TABLE_DIR") or Path.home() / ".workbuddy/sensitive"
    ).expanduser()
    if not (table / "words.txt").is_file():
        raise ValueError("没有可用词表，操作已停止。")
    try:
        script = str(_sensitive_scanner())
        command = (
            [sys.executable, "--exec", script, "--"]
            if getattr(sys, "frozen", False)
            else [sys.executable, "-X", "utf8", "-B", script]
        )
        result = subprocess.run(
            [*command, "--table-dir", str(table.resolve()), "--stdin", "--json"],
            input="\n".join(lines).encode("utf-8"),
            capture_output=True,
            creationflags=_NO_WINDOW,
            timeout=30,
        )
        report = json.loads(result.stdout)
        if not isinstance(report, dict):
            raise ValueError
        for key in ("a", "b", "crossline"):
            matches = report.get(key)
            if not isinstance(matches, list) or not all(
                isinstance(item, str) for item in matches
            ):
                raise ValueError
        clean = not report["a"]
        if report.get("ok") is not clean or result.returncode != (0 if clean else 1):
            raise ValueError
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ValueError("项目敏感信息扫描器未返回有效结果，操作已停止。") from exc
    pattern_count = 0
    for line in lines:
        if any(re.search(pattern, line) for pattern, _ in _SENSITIVE_PATTERNS):
            pattern_count += 1
    return len(report["a"]), pattern_count


def _confirm_scan(revisions=None):
    try:
        word_count, pattern_count = scan_sensitive(revisions)
    except ValueError as error:
        print(f"[中止] {error}", file=sys.stderr)
        return False
    if word_count or pattern_count:
        print(
            f"[中止] 待发布差异命中词表 {word_count} 次、路径模式 {pattern_count} 行，原文已隐藏。",
            file=sys.stderr,
        )
        return False
    return True


def _scoped_paths(paths):
    """从仓库根解释普通路径，拒绝越界和 Git 路径表达式。"""
    root = Path.cwd().resolve()
    result = []
    for value in paths:
        path = Path(value)
        if (
            path.is_absolute()
            or value.startswith(":")
            or any(char in value for char in "*?[")
        ):
            raise ValueError("--path 只接受仓库根下的普通相对路径。")
        resolved = (root / path).resolve()
        if (
            root not in resolved.parents
            or resolved.parts[len(root.parts)].lower() == ".git"
        ):
            raise ValueError("--path 不允许指定整个仓库、仓库外路径或 .git。")
        relative = path.as_posix()
        if ".." in path.parts:
            raise ValueError("--path 不允许使用父目录跳转。")
        if relative not in result:
            result.append(relative)
    return result


def _staged_outside(paths):
    if not paths:
        return False
    ok, outside, _ = git(
        [
            "diff",
            "--cached",
            "--name-only",
            "--no-renames",
            "-z",
            "--",
            *(":(exclude,literal)" + path for path in paths),
        ]
    )
    if not ok:
        raise ValueError("无法核对已有暂存范围，操作已停止。")
    return bool(outside)


def _push_plan():
    ok, branch, _ = git(["symbolic-ref", "--short", "HEAD"])
    if not ok:
        raise ValueError("无法确定当前分支。")
    remote_ok, remote, _ = git(["config", "--get", f"branch.{branch}.remote"])
    merge_ok, merge, _ = git(["config", "--get", f"branch.{branch}.merge"])
    upstream_ok, upstream, _ = git(["rev-parse", "--verify", "@{upstream}^{commit}"])
    head_ok, head, _ = git(["rev-parse", "--verify", "HEAD^{commit}"])
    if not (
        remote_ok
        and merge_ok
        and upstream_ok
        and head_ok
        and merge.startswith("refs/heads/")
    ):
        raise ValueError("当前分支需要一个可读取的上游分支。")
    valid_ref, _, _ = git(["check-ref-format", merge])
    if not valid_ref or not remote or remote.startswith("-") or remote == ".":
        raise ValueError("上游推送目标无效。")
    url_ok, _, _ = git(["remote", "get-url", "--push", remote])
    if not url_ok:
        raise ValueError("无法读取配置的远程推送目标。")
    return remote, merge, upstream, head


def _push_checked(dry=False, yes=False):
    try:
        remote, ref, upstream, head = _push_plan()
    except ValueError as error:
        print(f"[错误] {error}")
        return False
    print(f"推送目标 {remote}/{ref}，提交 {head[:12]}。")
    if upstream == head:
        print("本地分支与记录的上游相同。")
        return True
    if not _confirm_scan(f"{upstream}..{head}"):
        return False
    if dry:
        print("[预览] 已核对待推送提交，未连接远程。")
        return True
    if not yes:
        try:
            confirmed = input("执行以上推送？[y/N] ").strip().lower() in {"y", "yes"}
        except (EOFError, KeyboardInterrupt):
            confirmed = False
        if not confirmed:
            print("已取消。")
            return True
    ok, info = _push_with_fallback(remote, ref, head)
    print(("完成，" if ok else "[警告] ") + info)
    return ok


def _update_changelog(path, msg, mode=None):
    """把提交说明写入 Keep a Changelog 格式的 CHANGELOG.md，
    返回（是否写入，说明）。

    文件格式：`## [YYYY-MM-DD]` 日期小节（最新在上），其下按
    `### 新增 / 变更 / 修复 / 移除` 分类。
    类别由 commit type 决定；mode 参数仅为兼容旧调用保留。
    """
    if not os.path.isfile(path):
        return False, "未找到 CHANGELOG.md"

    with open(path, "r", encoding="utf-8", newline="") as handle:
        text = handle.read()

    desc = _parse_message(msg)["desc"] if _HEADER_RE.match(msg.splitlines()[0]) else msg
    items = [part.strip() for part in re.split(r"[;；]", desc) if part.strip()]
    if not items:
        return False, "提交说明没有可写入的描述"
    cat = _category_of(msg)
    day = datetime.now().strftime("%Y-%m-%d")
    lines = text.splitlines()

    date_re = re.compile(r"^## \[" + re.escape(day) + r"\]\s*$")
    dstart = next((i for i, line in enumerate(lines) if date_re.match(line)), None)
    if dstart is None:
        first = next(
            (i for i, line in enumerate(lines) if re.match(r"^## \[", line)), None
        )
        if first is None:
            first = next(
                (i for i, line in enumerate(lines) if re.match(r"^## ", line)),
                len(lines),
            )
        block = [f"## [{day}]", "", f"### {cat}", ""] + [f"- {x}" for x in items] + [""]
        if first > 0 and lines[first - 1].strip():
            block = [""] + block
        if first < len(lines) and lines[first].strip():
            block = block + [""]
        lines[first:first] = block
        out = "\n".join(lines).rstrip("\n") + "\n"
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(out)
        return True, f"已写入 CHANGELOG.md（{day} · {cat}）"

    dend = next(
        (j for j in range(dstart + 1, len(lines)) if re.match(r"^## ", lines[j])),
        len(lines),
    )
    chead = next(
        (
            j
            for j in range(dstart + 1, dend)
            if re.match(r"^###\s+" + re.escape(cat) + r"\s*$", lines[j])
        ),
        None,
    )
    if chead is None:
        # 按固定顺序插入类别；找不到顺位就在日期小节末尾新建
        rank = (
            _CATEGORY_ORDER.index(cat)
            if cat in _CATEGORY_ORDER
            else len(_CATEGORY_ORDER)
        )
        insert_at = dend
        for j in range(dstart + 1, dend):
            match = re.match(r"^###\s+(.+?)\s*$", lines[j])
            if (
                match
                and match.group(1) in _CATEGORY_ORDER
                and _CATEGORY_ORDER.index(match.group(1)) > rank
            ):
                insert_at = j
                break
        while insert_at > dstart + 1 and not lines[insert_at - 1].strip():
            insert_at -= 1
        block = ["", f"### {cat}", ""] + [f"- {x}" for x in items]
        if insert_at < len(lines) and lines[insert_at].strip():
            block.append("")
        lines[insert_at:insert_at] = block
    else:
        cend = next(
            (j for j in range(chead + 1, dend) if re.match(r"^### ", lines[j])), dend
        )
        at = cend
        while at > chead + 1 and not lines[at - 1].strip():
            at -= 1
        lines[at:at] = [f"- {x}" for x in items]

    out = "\n".join(lines).rstrip("\n") + "\n"
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(out)
    return True, f"已写入 CHANGELOG.md（{day} · {cat}）"


def _diagnose(err):
    """把 git 的报错归类成可读的提示。"""
    low = (err or "").lower()
    if "permission denied" in low or "publickey" in low:
        return "认证失败 —— SSH 密钥未被 GitHub 接受。请检查密钥与连通性。"
    if "could not resolve" in low or "name or service not known" in low:
        return "域名解析失败 —— 检查网络与 DNS 设置。"
    if "timed out" in low or "timeout" in low or "connection refused" in low:
        return "连接超时或被拒 —— 检查网络；若使用代理，请确认 git 的 http.proxy 设置。"
    if "no configured push destination" in low or "no remote" in low:
        return "未配置远程仓库 —— 请先执行 git remote add origin <仓库地址>。"
    if "repository not found" in low or "does not exist" in low:
        return "仓库不存在或无权限 —— 检查仓库名与账户，确认远程仓库已创建。"
    if "non-fast-forward" in low or "rejected" in low:
        return "远程有新提交，本地落后 —— 先执行 git pull --rebase 再推送。"
    return f"推送失败：{err.splitlines()[0][:120] if err else '未知原因'}"


def _push_with_fallback(remote, ref, head):
    command = [
        "push",
        "--no-follow-tags",
        "--recurse-submodules=no",
        remote,
        f"{head}:{ref}",
    ]
    """推送，失败时自动重试并尝试备选通道。返回 (是否成功, 说明)。"""
    for i, delay in enumerate([0, 3, 6]):
        if delay:
            print(f"    …等待 {delay} 秒后重试（第 {i} 次）")
            time.sleep(delay)
        ok, _, err = git(command)
        if ok:
            return True, "已推送" if i == 0 else f"已推送（第 {i + 1} 次尝试成功）"
        last = err or "未知原因"

    # 备选通道：SSH 换端口（443 不通时试 22，反之亦然）
    url = git(["remote", "get-url", "--push", remote])[1] or ""
    if url.lower().startswith("git@"):
        print("    …尝试备选通道：改用 22 端口")
        env_old = os.environ.get("GIT_SSH_COMMAND")
        os.environ["GIT_SSH_COMMAND"] = "ssh -p 22 -o StrictHostKeyChecking=accept-new"
        try:
            ok, _, err = git(command)
        finally:
            if env_old is None:
                os.environ.pop("GIT_SSH_COMMAND", None)
            else:
                os.environ["GIT_SSH_COMMAND"] = env_old
        if ok:
            print(
                "    √ 已通过 22 端口推送。若长期有效，可把 ~/.ssh/config 里的 Port 改为 22"
            )
            return True, "已推送（22 端口）"
        last = err or last

    return False, _diagnose(last)


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    argv = sys.argv[1:]
    if any(item in ("-h", "--help") for item in argv):
        print(_USAGE)
        return 0

    # --check：供 git 钩子（.git/hooks/pre-commit）调用，只检查不提交。
    # 必须在 chdir 之前处理：钩子触发时 cwd 是被提交的仓库，若先 chdir
    # 到
    # WorkingTools/tools/commit/，扫描的会是本工具集仓库的暂存区，
    # 防泄露实际失效。
    if argv == ["--check"]:
        return 0 if _confirm_scan() else 1

    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("message", nargs="?", default=_DEFAULT_MSG)
    parser.add_argument("--path", action="append", default=[])
    parser.add_argument("--repo", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--local", action="store_true")
    mode.add_argument("--push-only", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-lint", action="store_true")
    parser.add_argument("-y", action="store_true")
    parser.add_argument(
        "--log", nargs="?", const="auto", choices=sorted(_LEGACY_LOG_VALUES)
    )
    options = parser.parse_args(argv)
    if options.repo is not None:
        repository = options.repo.resolve()
        if not repository.is_dir():
            print("[错误] 指定仓库目录不存在。")
            return 1
        os.chdir(repository)
    else:
        os.chdir(Path(__file__).resolve().parent)
    ok, root, _ = git(["rev-parse", "--show-toplevel"])
    if not ok or (options.repo is not None and Path(root).resolve() != repository):
        print("[错误] 无法确定仓库根目录。")
        return 1
    os.chdir(root)
    if options.push_only:
        if options.path or options.log:
            print("[错误] --push-only 不修改暂存区或 CHANGELOG.md。")
            return 1
        return 0 if _push_checked(options.dry_run, options.y) else 1
    try:
        only = _scoped_paths(options.path)
    except ValueError as error:
        print(f"[错误] {error}")
        return 1
    msg = options.message

    # 1.5) 提交信息校验（--no-lint 仅应急跳过）
    if not options.no_lint:
        ok_msg, info = _lint_message(msg)
        if not ok_msg:
            print(f"[错误] 提交说明不符合约定：{info}\n")
            print(_LINT_HELP)
            return 1

    # 1) 检查改动
    log_target = None
    if options.log:
        target = Path("CHANGELOG.md")
        if target.is_symlink():
            print("[错误] CHANGELOG.md 不能为符号链接。")
            return 1
        if target.is_file():
            log_target = target
        elif options.log != "auto":
            print("[错误] 未找到 CHANGELOG.md。")
            return 1
    stage = list(only)
    if only and log_target and str(log_target) not in stage:
        stage.append(str(log_target))
    try:
        if _staged_outside(stage):
            print("[中止] 暂存区已有范围外改动。工作区和暂存区均未修改。")
            return 1
    except ValueError as error:
        print(f"[中止] {error}")
        return 1
    ok, status, err = git(
        [
            "--no-optional-locks",
            "--literal-pathspecs",
            "status",
            "--porcelain",
            "--untracked-files=all",
            *(["--", *only] if only else []),
        ]
    )
    if not ok:
        print(f"[错误] 不是 git 仓库，或 git 不可用：\n  {err}")
        return 1
    if not status and log_target is None:
        print("没有改动，无需提交。" if not only else "指定路径没有改动，无需提交。")
        return 0

    files = status.splitlines()
    if only:
        print(f"本次只提交这 {len(stage)} 个路径：")
        for item in stage:
            print(f"  {item}")
        print(f"（范围内共 {len(files)} 个文件有改动）")
    else:
        print(f"将要提交 {len(files)} 个文件的改动：")
        for line in files:
            print(f"  {line}")
    print(f"\n提交说明：{msg}")

    if log_target is not None:
        print(f"[预览] 确认后更新 CHANGELOG.md（{_category_of(msg)}）")

    if options.dry_run:
        print("\n[预览] 未修改工作区及暂存区。")
        return 0

    # 3) 确认（读不到输入就当取消 —— 绝不能因为输入被关掉就稀里糊涂提交
    # 并推送）
    if not options.y:
        try:
            prompt = "确认提交到本地" if options.local else "确认提交并推送"
            ans = input(f"\n{prompt}？[y/N] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\n已取消（没有读到确认输入）。")
            return 0
        if ans not in ("y", "yes"):
            print("已取消。")
            return 0

    try:
        if _staged_outside(stage):
            print("[中止] 确认期间出现范围外暂存改动。")
            return 1
    except ValueError as error:
        print(f"[中止] {error}")
        return 1

    if log_target is not None:
        written, info = _update_changelog(log_target, msg)
        print(("[OK] " if written else "[错误] ") + info)
        if not written:
            return 1

    if stage:
        print(f"\n==> 暂存指定路径（{len(stage)} 项）")
        ok, _, err = git(["--literal-pathspecs", "add", "-A", "--", *stage])
    else:
        print("\n==> 暂存工作区全部改动")
        ok, _, err = git(["add", "-A"])
    if not ok:
        print(f"[错误] 暂存失败：\n  {err}")
        return 1

    if not _confirm_scan():
        return 1
    try:
        if _staged_outside(stage):
            print("[中止] 已检测到范围外暂存改动。")
            return 1
    except ValueError as error:
        print(f"[中止] {error}")
        return 1

    # 6) 提交
    print(f"==> 提交：{msg}")
    ok, _, err = git(["commit", "-m", msg])
    if not ok:
        print(f"[错误] 提交失败：\n  {err}")
        return 1

    if options.local:
        print("完成，已提交到本地。")
        return 0

    # 7) 推送（失败时重试、尝试备选通道，并明确告知本地已提交）
    print("==> 核查已配置的上游")
    if not _push_checked(yes=True):
        print("\n本地提交已成功，仅未推送到远程。")
        print("解决失败原因后使用 --push-only 重新检查并推送。")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
