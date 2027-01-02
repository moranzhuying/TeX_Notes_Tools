#!/usr/bin/env python3
"""git_setup.py — Git 基本信息设置。

从 manager.py 剥离出来的「新环境准备」部分：检测环境、配置全局账户、配置
SSH。
这三项只在**首次配置**时用一次，而仓库管理是日常操作，所以分开：
放在一起会让日常工作区的面板长期挂着几条几乎不用的选项。

三者都操作**全局**配置（`git config --global`、`~/.ssh/`），
与具体笔记区无关。

用法：
    python git_setup.py
"""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

#: 启动外部命令时不弹控制台窗口（GUI 子系统程序调控制台程序会弹黑窗）
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# 账户名从 manager 的配置里取（仅用于生成密钥时的注释），
# 取不到就用默认值
_MANAGER_CONF = Path(__file__).resolve().parent.parent / "manager" / "manager.conf"

_SSH_CONFIG_BLOCK = """Host github.com
    HostName ssh.github.com
    Port 443
    User git
"""


# 基础


def run(cmd, cwd=None, timeout=120):
    """执行外部命令，返回（是否成功，标准输出，标准错误）。"""
    try:
        result = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            creationflags=_NO_WINDOW,
        )
        return result.returncode == 0, result.stdout.strip(), result.stderr.strip()
    except FileNotFoundError:
        return False, "", f"未找到命令：{cmd[0]}"
    except subprocess.TimeoutExpired:
        return False, "", "命令超时"


def _git(args, cwd=None):
    return run(["git"] + args, cwd=cwd)


def ensure_github_443(content):
    """确保 ~/.ssh/config 里的 github.com 走 ssh.github.com:443。

    返回 (新内容, 状态)，状态为 'already' / 'patched' / 'appended'。
    ssh 只认**第一个**匹配的 Host 段，已有 `Host github.com`
    时再追加一段
    是无效的（第二段永远不生效），所以必须就地补 HostName / Port。
    """
    lines = content.splitlines()
    start = next(
        (
            i
            for i, line in enumerate(lines)
            if re.fullmatch(r"\s*Host\s+github\.com\s*", line, flags=re.I)
        ),
        None,
    )
    if start is None:
        if not content:
            return _SSH_CONFIG_BLOCK, "appended"
        sep = "\n" if content.endswith("\n") else "\n\n"
        return content + sep + _SSH_CONFIG_BLOCK, "appended"

    end = next(
        (
            j
            for j in range(start + 1, len(lines))
            if re.match(r"\s*(?:Host|Match)\s+", lines[j], flags=re.I)
        ),
        len(lines),
    )
    block = lines[start:end]
    fixed, changed = [], False
    host_done = port_done = False
    for line in block:
        if re.match(r"\s*HostName\s+", line, flags=re.I):
            host_done = True
            if line.split()[-1].lower() != "ssh.github.com":
                line = re.sub(r"(?i)(\s*HostName\s+)\S+", r"\1ssh.github.com", line)
                changed = True
        elif re.match(r"\s*Port\s+", line, flags=re.I):
            port_done = True
            if line.split()[-1] != "443":
                line = re.sub(r"(?i)(\s*Port\s+)\S+", r"\g<1>443", line)
                changed = True
        fixed.append(line)

    extra = []
    if not host_done:
        extra.append("    HostName ssh.github.com")
    if not port_done:
        extra.append("    Port 443")
    if not extra and not changed:
        return content, "already"
    if extra:
        fixed = [fixed[0]] + extra + fixed[1:]
    result = "\n".join(lines[:start] + fixed + lines[end:])
    if content.endswith("\n"):
        result += "\n"
    return result, "patched"


def _clear():
    """清屏，使画面只保留当前选项的内容（与其它工具保持一致）。"""
    try:
        subprocess.run(
            ["cmd", "/c", "cls"] if os.name == "nt" else ["clear"], check=False
        )
    except Exception:
        print("\n" * 40)


def _pause():
    print()
    try:
        input("按回车返回面板…")
    except EOFError:
        pass


def _load_account():
    """从 manager.conf 读账户名（用作密钥注释），读不到返回空串。"""
    if not _MANAGER_CONF.is_file():
        return ""
    for line in _MANAGER_CONF.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("#") or "=" not in line:
            continue
        k, text = line.split("=", 1)
        if k.strip() == "account":
            return text.strip()
    return ""


# 功能


def _check_env(test=False):
    print("【一】环境检测\n")
    ok, out, _ = run(["git", "--version"])
    print(f"  Git 安装　　　：{out if ok else '× 未安装或不在 PATH 中'}")

    if ok:
        _, name, _ = _git(["config", "--global", "user.name"])
        _, mail, _ = _git(["config", "--global", "user.email"])
        print(f"  用户名　　　　：{name or '× 未配置'}")
        print(f"  邮箱　　　　　：{mail or '× 未配置'}")
        if not name or not mail:
            print("     ↓ 可用本面板选项 2 配置")

    ssh_dir = Path.home() / ".ssh"
    keys = (
        sorted(path.name for path in ssh_dir.glob("*.pub")) if ssh_dir.is_dir() else []
    )
    print(f"  SSH 公钥　　　：{', '.join(keys) if keys else '× 未找到'}")

    cfg_file = ssh_dir / "config"
    has_cfg = cfg_file.is_file() and "ssh.github.com" in cfg_file.read_text(
        encoding="utf-8", errors="replace"
    )
    print(
        f"  SSH 配置　　　：{'已指向 ssh.github.com:443 √' if has_cfg else '× 未配置 443 端口'}"
    )
    if not has_cfg:
        print("     ↓ 可用本面板选项 3 配置")

    return int(not (test_connection() if test else ok))


def test_connection():
    ok, out, err = run(
        [
            "ssh",
            "-T",
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "UpdateHostKeys=no",
            "git@github.com",
        ],
        timeout=30,
    )
    message = (out + " " + err).strip()
    authenticated = ok or "successfully authenticated" in message.lower()
    print("  √ 认证成功" if authenticated else "  × 认证失败，检查 SSH 信任及凭据。")
    return authenticated


def _config_git(new_name=None, new_mail=None):
    """配置 Git 账户。给了值就直接设，否则走交互提问。"""
    print("【二】配置 Git 账户\n")
    _, name, _ = _git(["config", "--global", "user.name"])
    _, mail, _ = _git(["config", "--global", "user.email"])
    print(f"  当前用户名：{name or '（空）'}")
    print(f"  当前邮箱　：{mail or '（空）'}\n")

    if new_name is None:
        new_name = input("新的用户名（回车保持不变）：").strip()
    else:
        new_name = str(new_name).strip()
    if new_mail is None:
        new_mail = input("新的邮箱（回车保持不变）：").strip()
    else:
        new_mail = str(new_mail).strip()

    success = True
    if new_name:
        ok, _, err = _git(["config", "--global", "user.name", new_name])
        print(f"  用户名已设为 {new_name}" if ok else f"  × 设置失败：{err}")
        success &= ok
    if new_mail:
        ok, _, err = _git(["config", "--global", "user.email", new_mail])
        print(f"  邮箱已设为 {new_mail}" if ok else f"  × 设置失败：{err}")
        success &= ok
    if not new_name and not new_mail:
        print("  未作改动。")
    return int(not success)


def _config_ssh(gen_key=None, write_443=None, test=None):
    """配置 SSH。三个开关给 None 时走交互提问，给值则直接用。"""
    print("【三】配置 SSH\n")
    ssh_dir = Path.home() / ".ssh"
    key = ssh_dir / "id_ed25519"
    if key.is_file():
        print(f"  密钥已存在：{key.name}")
    else:
        if gen_key is None:
            ans = input("  未找到 ed25519 密钥，现在生成？[y/N] ").strip().lower()
            want = ans in ("y", "yes")
        else:
            want = bool(gen_key)
        if want:
            pub = key.with_suffix(".pub")
            if key.is_symlink() or pub.exists() or pub.is_symlink():
                print("  × 密钥路径已有内容，请先检查现有密钥对。")
                return 1
            ssh_dir.mkdir(mode=0o700, exist_ok=True)
            ok, _, err = run(
                [
                    "ssh-keygen",
                    "-t",
                    "ed25519",
                    "-N",
                    "",
                    "-C",
                    _load_account() or "note",
                    "-f",
                    str(key),
                ]
            )
            print("  √ 已生成密钥" if ok else f"  × 生成失败：{err}")
            if not ok:
                return 1
        else:
            print("  跳过密钥生成。")

    cfg_file = ssh_dir / "config"
    original = cfg_file.read_bytes() if cfg_file.is_file() else None
    content = original.decode("utf-8") if original is not None else ""
    new_content, state = ensure_github_443(content)
    if state == "already":
        print("  SSH config 已指向 ssh.github.com:443 √")
    else:
        if write_443 is None:
            ans = (
                input("  为 github.com 配置 443 端口？（国内网络通常需要）[y/N] ")
                .strip()
                .lower()
            )
            want = ans in ("y", "yes")
        else:
            want = bool(write_443)
        if want:
            if ssh_dir.is_symlink() or cfg_file.is_symlink():
                print("  × SSH 配置路径指向链接，已停止写入。")
                return 1
            ssh_dir.mkdir(mode=0o700, exist_ok=True)
            if original is None:
                with cfg_file.open("x", encoding="utf-8", newline="") as stream:
                    stream.write(new_content)
            else:
                with NamedTemporaryFile(
                    prefix="config-backup-", dir=ssh_dir, delete=False
                ) as backup:
                    backup.write(original)
                    print(f"  原配置备份：{backup.name}")
                with NamedTemporaryFile(
                    prefix="config-update-", dir=ssh_dir, delete=False
                ) as update:
                    update.write(new_content.encode("utf-8"))
                if cfg_file.read_bytes() != original or cfg_file.is_symlink():
                    print(f"  × 配置在预览后变化。预备文件：{update.name}")
                    return 1
                os.replace(update.name, cfg_file)
            print(
                "  √ 已写入 ~/.ssh/config"
                if state == "appended"
                else "  √ 已在原有 Host github.com 段内补上 443"
            )

    pub = key.with_suffix(".pub")
    if pub.is_file():
        print("\n  公钥内容（复制到 GitHub → Settings → SSH keys）：\n")
        print("  " + "-" * 60)
        for line in pub.read_text(encoding="utf-8").strip().splitlines():
            print(f"  {line}")
        print("  " + "-" * 60)

    if test is None:
        test = input("\n  现在测试连通性？[y/N] ").strip().lower() in ("y", "yes")
    return int(not test_connection()) if test else 0


# 面板


def _show_menu():
    print("=" * 62)
    print("  Git 基本信息设置")
    print("=" * 62)
    print("  1. 检测环境（git 安装 / 用户配置 / SSH 密钥 / 远程连通性）")
    print("  2. 配置 Git 账户（用户名、邮箱）")
    print("  3. 配置 SSH（生成密钥 / 写 config / 显示公钥 / 测试连通）")
    print("-" * 62)
    print("  0. 退出")
    print("=" * 62)


def _parse_cli(argv):
    """解析非交互子命令（图形面板用）。"""
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--check", action="store_true", help="检测环境")
    ap.add_argument("--account", action="store_true", help="配置 Git 账户")
    ap.add_argument("--name", help="Git 用户名")
    ap.add_argument("--email", help="Git 邮箱")
    ap.add_argument("--ssh", action="store_true", help="配置 SSH")
    ap.add_argument("--gen-key", action="store_true", help="生成 ed25519 密钥")
    ap.add_argument(
        "--write-443", action="store_true", help="写 ssh config 的 443 端口"
    )
    ap.add_argument("--test", action="store_true", help="测试连通性")
    return ap.parse_args(argv)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    if "-h" in sys.argv or "--help" in sys.argv:
        print(__doc__)
        return 0
    cli = _parse_cli(sys.argv[1:])
    try:
        if cli.check:
            return _check_env(test=cli.test)
        if cli.account:
            return _config_git(cli.name or "", cli.email or "")
        if cli.ssh:
            return _config_ssh(
                gen_key=cli.gen_key, write_443=cli.write_443, test=cli.test
            )
    except (OSError, UnicodeError) as error:
        print(f"  × 配置操作失败：{error}")
        return 1

    actions = {"1": _check_env, "2": _config_git, "3": _config_ssh}

    while True:
        _clear()
        _show_menu()
        try:
            text = input("\n  可多选，用英文逗号分隔（如 1,3）：").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if not text or text == "0":
            break

        for part in re.split(r"[,，\s]+", text):
            if part in actions:
                _clear()
                actions[part]()
                _pause()

    _clear()
    print("  已退出 Git 基本信息设置。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
