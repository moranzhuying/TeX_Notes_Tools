#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
commit.py — 一键提交脚本（Python 版，Windows 可直接运行）

提交信息遵循 Conventional Commits 1.0.0（标准九类）：
    <type>(<scope>): <祈使句描述>
    [空行 + 可选正文]

用法：
    python commit.py "feat(terms): 补入 12 条待终审条目"
    python commit.py "fix(content): 改正常数 3 的笔误" -y
    python commit.py "fix(content): 改正常数 3 的笔误" --dry-run
    python commit.py "docs(readme): 精简目录说明" --log auto
    python commit.py "docs(readme): 精简目录说明" --log config
    python commit.py "docs(readme): 精简目录说明" --path README.md

    --log 分类：
      config   写入 CHANGELOG 的「tex 配置调整」
      content  写入 CHANGELOG 的「正文内容调整」
      auto     按 type/scope 自动判断（规则见 classify）
    写入 CHANGELOG 时只保留冒号后的描述，多个片段用分号分隔。
    --no-lint 跳过提交信息格式校验（仅应急，不改写历史提交）。
    --path 可重复，只提交指定路径，其余改动留在工作区。
    推送走 SSH（GitHub 443 端口已配置）。
"""
import os
import re
import subprocess
import sys
import time
from datetime import datetime

#: 启动外部命令时不弹控制台窗口（GUI 子系统程序调控制台程序会弹黑窗）
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


DEFAULT_MSG = "chore(content): 更新笔记"

# 标准九类（Conventional Commits 1.0.0 + commitlint 常用集合的子集）
ALLOWED_TYPES = ("build", "chore", "docs", "feat", "fix",
                 "refactor", "revert", "style", "test")

# 标题：<type>(<scope>)!: <描述>，冒号必须是半角并跟一个空格；scope 为小写英文标识
HEADER_RE = re.compile(
    r"^(build|chore|docs|feat|fix|refactor|revert|style|test)"
    r"(?:\(([a-z0-9][a-z0-9._/-]*)\))?(!)?: (\S.*)$")

# auto 分类口径：这些 type 一律进「tex 配置调整」；其余看 scope 是否属于配置域
CONFIG_TYPES = {"build", "docs", "style", "test"}
CONFIG_SCOPES = {"build", "changelog", "config", "docs", "readme", "setup",
                 "structure", "tex", "toc", "tooling", "tools"}

USAGE = """用法：python commit.py "<type>(<scope>): <描述>" [选项]

  type 取 feat / fix / docs / refactor / style / chore / build / test / revert 九类之一；
  scope 可选，小写英文，常用 terms / content / materials / docs / tex / tooling / toc / source。
  描述用中文祈使句，句末不加标点，整个标题不超过 72 字符；正文与标题之间空一行。

  选项
  -y              跳过提交前确认
  --dry-run       只显示将提交的文件与说明，不实际执行
  --log 分类      同时把描述写入 CHANGELOG.md，分类取 config / content / auto
  --path 路径     只提交指定路径，可重复
  --no-lint       跳过提交信息格式校验（仅应急）
"""""

LINT_HELP = """提交信息格式（Conventional Commits 1.0.0）：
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


def git(args):
    """执行 git 命令，返回 (是否成功, 标准输出, 标准错误)。"""
    try:
        r = subprocess.run(["git"] + args, capture_output=True, text=True,
                           encoding="utf-8", errors="replace",
                           creationflags=NO_WINDOW)
        return r.returncode == 0, r.stdout.strip(), r.stderr.strip()
    except FileNotFoundError:
        # 与 manager.run() / git_setup 一致：命令缺失时给中文提示，不抛栈
        return False, "", "未找到命令：git"


class MessageError(ValueError):
    """提交说明不符合约定。"""


def parse_message(msg):
    """解析并校验提交说明，返回 dict(type, scope, breaking, desc, body)。

    规则：首行为 <type>(<scope>)!: <描述>（冒号半角加空格，scope 可省）；
    描述非空、不以标点结尾；整条首行不超过 72 字符；有正文时第二行必须为空行。
    """
    text = (msg or "").strip("\n")
    if not text.strip():
        raise MessageError("提交说明为空")
    lines = text.splitlines()
    header = lines[0].rstrip()
    if len(header) > 72:
        raise MessageError(f"标题 {len(header)} 字符，超过 72 字符上限")
    m = HEADER_RE.match(header)
    if not m:
        raise MessageError("标题不符合 <type>(<scope>): <描述>，须用英文半角冒号加空格")
    typ, scope, bang, desc = m.group(1), m.group(2), m.group(3), m.group(4).strip()
    if not desc:
        raise MessageError("冒号后缺少描述")
    if desc[-1] in "。.；;，,、":
        raise MessageError("描述末尾不要加标点")
    if len(lines) > 1 and lines[1].strip() != "":
        raise MessageError("标题与正文之间要空一行")
    body = "\n".join(lines[1:]).strip()
    return {"type": typ, "scope": scope or "", "breaking": bool(bang),
            "desc": desc, "body": body}


def lint_message(msg):
    """校验通过返回 (True, dict)，失败返回 (False, 原因)。"""
    try:
        return True, parse_message(msg)
    except MessageError as ex:
        return False, str(ex)


def classify(msg):
    """auto 分类：docs/build/style/test 或配置域 scope 归 config，其余归 content。"""
    parsed = parse_message(msg)
    if parsed["type"] in CONFIG_TYPES or parsed["scope"] in CONFIG_SCOPES:
        return "config"
    return "content"


# ---------------------------------------------------------------- 敏感信息检查
#
# 提交前把关：将要提交的新增内容里若出现本机路径或工作区专有词，直接中止提交。
# 目的是让"别把本机信息推到公开仓库"从"靠记性"变成"靠机制"。
#
# 内置模式只放"任何机器上都算本机特征"的通用形态；具体到这台机器的词
# （用户名、工作区目录名、笔记名等）请写进 .sensitive-words.txt ——
# 那样既能覆盖，又不会让本文件自身变成新的泄露源。

SENSITIVE_PATTERNS = (
    (r"[A-Za-z]:\\+Users\\+[^\\\s\"'）)，。]+", "Windows 用户目录路径"),
    (r"/(?:Users|home)/[A-Za-z0-9._-]{2,}", "Unix 用户目录路径"),
)


def load_sensitive_words():
    r"""收集本机专有词表。

    从脚本所在目录逐级向上（最多 4 级）把沿途遇到的 .sensitive-words.txt 全部合并：
    工作区根目录放一份通用的，某个仓库内可再放一份该仓库专属的。
    词表文件不纳入版本控制。
    """
    words = []
    d = os.path.dirname(os.path.abspath(__file__))
    for _ in range(4):
        f = os.path.join(d, ".sensitive-words.txt")
        if os.path.isfile(f):
            try:
                with open(f, encoding="utf-8", errors="ignore") as fh:
                    for ln in fh:
                        ln = ln.strip()
                        if ln and not ln.startswith("#"):
                            words.append(ln)
            except OSError:
                pass
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return words


def scan_sensitive():
    r"""扫描暂存区里**新增的行**，返回 [(文件, 类别, 片段)]。

    只查新增行：被删掉的内容不会造成泄露，这样「清理本机信息」这类提交不会被误拦。
    """
    ok, out, err = git(["-c", "core.quotepath=false",
                        "diff", "--cached", "--unified=0"])
    if not ok:
        # 不能把「git 执行失败」当成「无命中」静默放行
        print("[警告] 无法读取暂存区，本次跳过扫描：\n  %s"
              % (err or "")[:200], file=sys.stderr)
        return []
    if not out:
        return []
    words = load_sensitive_words()
    hits = []
    cur = ""
    for ln in out.splitlines():
        if ln.startswith('+++ "b/'):
            cur = ln[7:].rstrip('"')
            continue
        if ln.startswith("+++ b/"):
            cur = ln[6:]
            continue
        if ln.startswith("diff --git ") or ln.startswith("@@") or ln.startswith("--- "):
            continue
        if not ln.startswith("+"):
            continue
        text = ln[1:]
        for pat, label in SENSITIVE_PATTERNS:
            if re.search(pat, text):
                hits.append((cur, label, text.strip()))
                break
        else:
            for w in words:
                if w in text:
                    hits.append((cur, "专有词「%s」" % w, text.strip()))
                    break
    return hits


def update_changelog(path, msg, mode):
    """把提交说明写入 CHANGELOG.md 对应日期下，返回 (是否写入, 说明)。"""
    if not os.path.isfile(path):
        return False, "未找到 CHANGELOG.md"

    with open(path, "r", encoding="utf-8", newline="") as f:
        text = f.read()

    section = {"config": "## tex 配置调整", "content": "## 正文内容调整"}[mode]
    if section not in text:
        return False, (
            "CHANGELOG.md 中未找到「{}」节；当前用的是"
            "「## YYYY-MM-DD 更新概览」格式，请手动补记".format(section))

    now = datetime.now()
    year, month, day = f"{now.year} 年", f"{now.month} 月", now.strftime("%Y-%m-%d")
    # CHANGELOG 只收冒号后的裸描述（去掉 type/scope 前缀），多片段按分号拆条
    desc = parse_message(msg)["desc"] if HEADER_RE.match(msg.splitlines()[0]) else msg
    items = [p.strip() for p in re.split(r"[;；]", desc) if p.strip()]

    head, _, tail = text.partition(section)

    # 该分类段的正文（到下一个 ## 为止）
    m = re.search(r"^(## .*)$", tail, re.M)
    body = tail[:m.start()] if m else tail
    rest = tail[m.start():] if m else ""

    # 定位/新建「日」小节，并计算当天已有的提交次数
    day_head = f"##### {day}"
    if day_head in body:
        # 统计该日已有的「第 N 次提交」数目
        seg_start = body.index(day_head)
        # 到「下一个标题」为止（不只下一个日标题）——否则当天恰为某月末日时，
        # 段尾会吞掉下个月的「#### N 月」标题，使新提交块被插到错误的月份下。
        nxt = re.search(r"^#{2,} ", body[seg_start + len(day_head):], re.M)
        seg_end = seg_start + len(day_head) + (nxt.start() if nxt else len(body) - seg_start - len(day_head))
        seg = body[seg_start:seg_end]
        count = len(re.findall(r"^\*\*第 \d+ 次提交\*\*", seg, re.M))
        new_block = f"**第 {count + 1} 次提交**\n\n" + "".join(f"- {i}\n" for i in items) + "\n"
        body = body[:seg_end].rstrip("\n") + "\n\n" + new_block + body[seg_end:].lstrip("\n")
    else:
        new_block = (f"{day_head}\n\n**第 1 次提交**\n\n"
                     + "".join(f"- {i}\n" for i in items) + "\n")
        # 依 年 → 月 → 日 的倒序定位插入点
        block = ""
        if f"### {year}" not in body:
            block = f"### {year}\n\n"
        if f"#### {month}" not in body:
            block += f"#### {month}\n\n"
        if f"### {year}" in body:
            yi = body.index(f"### {year}")
            if f"#### {month}" in body[yi:]:
                mi = yi + body[yi:].index(f"#### {month}")
                # 插到该月下最前（倒序）
                line_end = body.find("\n", mi)
                line_end = len(body) if line_end < 0 else line_end + 1
                body = body[:line_end] + "\n" + new_block + body[line_end:].lstrip("\n")
            else:
                # 该年存在但本月没有：插到该年标题行之后
                line_end = body.find("\n", yi)
                line_end = len(body) if line_end < 0 else line_end + 1
                body = body[:line_end] + "\n" + block + new_block + body[line_end:].lstrip("\n")
        else:
            # 该年不存在：插到本分类段最前
            body = block + new_block + "\n" + body.lstrip("\n")

    out = head + section + "\n\n" + body.strip("\n") + "\n" + ("\n" + rest.lstrip("\n") if rest else "")
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(out)
    label = "tex 配置调整" if mode == "config" else "正文内容调整"
    return True, f"已写入 CHANGELOG.md 的「{label}」（{day}）"


def diagnose(err):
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


def push_with_fallback():
    """推送，失败时自动重试并尝试备选通道。返回 (是否成功, 说明)。"""
    for i, delay in enumerate([0, 3, 6]):
        if delay:
            print(f"    …等待 {delay} 秒后重试（第 {i} 次）")
            time.sleep(delay)
        ok, _, err = git(["push"])
        if ok:
            return True, "已推送" if i == 0 else f"已推送（第 {i + 1} 次尝试成功）"
        last = err or "未知原因"

    # 备选通道：SSH 换端口（443 不通时试 22，反之亦然）
    url = git(["remote", "get-url", "origin"])[1] or ""
    if url.lower().startswith("git@"):
        print("    …尝试备选通道：改用 22 端口")
        env_old = os.environ.get("GIT_SSH_COMMAND")
        os.environ["GIT_SSH_COMMAND"] = "ssh -p 22 -o StrictHostKeyChecking=accept-new"
        try:
            ok, _, err = git(["push"])
        finally:
            if env_old is None:
                os.environ.pop("GIT_SSH_COMMAND", None)
            else:
                os.environ["GIT_SSH_COMMAND"] = env_old
        if ok:
            print("    ✓ 已通过 22 端口推送。若长期有效，可把 ~/.ssh/config 里的 Port 改为 22")
            return True, "已推送（22 端口）"
        last = err or last

    return False, diagnose(last)


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    argv = sys.argv[1:]
    if any(a in ("-h", "--help") for a in argv):
        print(USAGE)
        return 0

    # --check：供 git 钩子（.git/hooks/pre-commit）调用，只检查不提交。
    # 必须在 chdir 之前处理：钩子触发时 cwd 是被提交的仓库，若先 chdir 到
    # Tools/commit/，扫描的会是本工具集仓库的暂存区，防泄露实际失效。
    if "--check" in argv:
        hits = scan_sensitive()
        if not hits:
            return 0
        p = sys.stderr
        p.write("[中止] 待提交内容里有 %d 处本机信息：\n" % len(hits))
        for path, label, text in hits[:15]:
            p.write("  %s  [%s]\n      %s\n" % (path, label, text[:100]))
        if len(hits) > 15:
            p.write("  …（其余 %d 处）\n" % (len(hits) - 15))
        p.write("\n本次提交已中止。请改掉这些内容后重新提交；\n")
        p.write("确需强行提交可用：git commit --no-verify\n")
        return 1

    os.chdir(os.path.dirname(os.path.abspath(__file__)))

    dry = "--dry-run" in argv
    yes = "-y" in argv
    no_lint = "--no-lint" in argv
    log_mode = None
    if "--log" in argv:
        i = argv.index("--log")
        log_mode = argv[i + 1] if i + 1 < len(argv) and not argv[i + 1].startswith("-") else "auto"
        del argv[i:i + 2]
    # --path 可重复，限定本次提交的路径。不给则提交工作区全部改动——
    # 并行会话各有半成品时，全量暂存会把别人的未完成改动一起带进提交。
    only = []
    while "--path" in argv:
        i = argv.index("--path")
        if i + 1 >= len(argv) or argv[i + 1].startswith("-"):
            print("[错误] --path 后面要跟一个路径；可重复写多次。")
            return 1
        only.append(argv[i + 1])
        del argv[i:i + 2]
    argv = [a for a in argv if not a.startswith("-")]
    msg = argv[0] if argv else DEFAULT_MSG

    # 1.5) 提交信息校验（--no-lint 仅应急跳过）
    if not no_lint:
        ok_msg, info = lint_message(msg)
        if not ok_msg:
            print(f"[错误] 提交说明不符合约定：{info}\n")
            print(LINT_HELP)
            return 1

    # 1) 检查改动
    ok, status, err = git(["status", "--porcelain"] + (["--"] + only if only else []))
    if not ok:
        print(f"[错误] 不是 git 仓库，或 git 不可用：\n  {err}")
        return 1
    if not status:
        print("没有改动，无需提交。" if not only else "指定路径没有改动，无需提交。")
        return 0

    files = status.splitlines()
    if only:
        print(f"本次只提交这 {len(only)} 个路径：")
        for p in only:
            print(f"  {p}")
        print(f"（范围内共 {len(files)} 个文件有改动）")
    else:
        print(f"将要提交 {len(files)} 个文件的改动：")
        for line in files[:15]:
            print(f"  {line}")
        if len(files) > 15:
            print(f"  …（其余 {len(files) - 15} 个）")
    print(f"\n提交说明：{msg}")

    # 2) CHANGELOG 联动
    log_target = None
    if log_mode:
        mode = classify(msg) if log_mode == "auto" else log_mode
        if mode not in ("config", "content"):
            print(f"[错误] --log 的分类应为 config / content / auto，收到「{log_mode}」")
            return 1
        if dry:
            print(f"[预览] 将写入 CHANGELOG.md（{mode}）")
        else:
            # CHANGELOG 定位：先看脚本同级（笔记仓库根，脚本就在仓库根），
            # 再逐级上探（Tools 布局下脚本在 tools/commit/，Tools 根在上两级）。
            # 一份脚本要在两种布局下都能用，不能写死层数。
            here = os.path.dirname(os.path.abspath(__file__))
            cands = []
            d = here
            for _ in range(3):
                cands.append(os.path.join(d, "CHANGELOG.md"))
                parent = os.path.dirname(d)
                if parent == d:
                    break
                d = parent
            target = next((c for c in cands if os.path.isfile(c)), cands[0])
            written, info = update_changelog(target, msg, mode)
            print(("[提示] " if not written else "[OK] ") + info)
            if not written and log_mode != "auto":
                return 1
            if written:
                log_target = target

    if dry:
        print("\n[预览] --dry-run：未执行任何 git 操作。")
        return 0

    # 3) 确认（读不到输入就当取消 —— 绝不能因为输入被关掉就稀里糊涂提交并推送）
    if not yes:
        try:
            ans = input("\n确认提交并推送？[y/N] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\n已取消（没有读到确认输入）。")
            return 0
        if ans not in ("y", "yes"):
            print("已取消。")
            return 0

    # 4) 暂存
    if only:
        # --log 改写了 CHANGELOG；--path 只列部分文件时也要把它一并暂存
        stage = list(only)
        if log_target:
            rel = os.path.relpath(log_target, os.getcwd()).replace(os.sep, "/")
            if rel not in stage:
                stage.append(rel)
        print(f"\n==> 暂存指定路径（{len(stage)} 项）")
        ok, _, err = git(["add", "--"] + stage)
    else:
        print("\n==> 暂存工作区全部改动")
        ok, _, err = git(["add", "-A"])
    if not ok:
        print(f"[错误] 暂存失败：\n  {err}")
        return 1

    # 5) 敏感信息检查：命中即中止，既不提交也不推送
    hits = scan_sensitive()
    if hits:
        print(f"\n[中止] 待提交内容里有 {len(hits)} 处本机信息：")
        for path, label, text in hits[:15]:
            print(f"  {path}  [{label}]")
            print(f"      {text[:100]}")
        if len(hits) > 15:
            print(f"  …（其余 {len(hits) - 15} 处）")
        print("\n处理办法：把这些内容改掉或删掉，再重新运行本脚本。")
        print("若已确认无误、确实要提交，可绕开本检查：")
        print('  git commit -m "chore(content): 说明" && git push')
        return 1

    # 6) 提交
    print(f"==> 提交：{msg}")
    ok, _, err = git(["commit", "-m", msg])
    if not ok:
        print(f"[错误] 提交失败：\n  {err}")
        return 1

    # 7) 推送（失败时重试、尝试备选通道，并明确告知本地已提交）
    print("==> 推送到 GitHub")
    ok, info = push_with_fallback()
    if not ok:
        print(f"[警告] {info}")
        print("\n本地提交已成功，仅未推送到远程。")
        print("网络恢复后单独运行下面这条命令即可：")
        print("  git push")
        return 1

    print(f"完成，{info}。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
