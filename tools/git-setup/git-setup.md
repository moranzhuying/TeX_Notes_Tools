# git_setup.py

首次配置 Git 基本信息：检测环境、设置全局账户与配置 SSH。三项修改都作用于 `git config --global` 与 `~/.ssh/`，与具体笔记仓库无关。

## 运行

```bash
python git_setup.py
```

不带命令行参数时进入面板；总面板选项 1 进入同一界面。可多选，用英文逗号分隔（如 `1,3`）；回车或 `0` 退出，每项完成后按回车返回面板。

| 选项 | 作用 | 修改范围 |
|---|---|---|
| 1 | 检查 `git --version`、全局 `user.name` / `user.email`、`~/.ssh` 下的 `*.pub`、`~/.ssh/config` 是否含 `ssh.github.com`（只看子串，不校验完整段）；交互选项 1 不执行 `ssh -T`，非交互 `--check --test` 才测试连通性 | 不改文件 |
| 2 | 显示当前全局用户名与邮箱，逐项询问新值，回车保持 | `git config --global` 的 `user.name` / `user.email` |
| 3 | 配置 SSH，步骤见下 | `~/.ssh/id_ed25519`（含 `.pub`）、`~/.ssh/config` |

## SSH 配置

1. `~/.ssh/` 不存在时以 `0700` 创建。
2. 没有 `id_ed25519` 时询问是否生成；确认后执行 `ssh-keygen -t ed25519 -N "" -C <注释> -f ~/.ssh/id_ed25519`。注释取 `manager/manager.conf` 的 `account`，不可用时取 `note`。
3. `~/.ssh/config` 中 `github.com` 未指向 `ssh.github.com:443` 时询问是否配置：已有 `Host github.com` 段就在该段内就地补齐或修正 `HostName` / `Port`（保留其余行）；没有该段时在文件末尾追加以下配置：

```text
Host github.com
    HostName ssh.github.com
    Port 443
    User git
```

4. 打印 `id_ed25519.pub` 全文，供粘贴到 GitHub 的 SSH keys 页面。
5. 询问是否测试连通性。

## 注意

- 选项 1 对 `~/.ssh/config` 只检查文件内容是否含子串 `ssh.github.com`。连通性测试（`--check --test` 或配置 SSH 时选择测试）执行 `ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes -o UpdateHostKeys=no git@github.com`；命令返回 0 或输出包含 `successfully authenticated` 即报告认证成功（认证成功时退出码仍可能非 0）。
- 选项 2 只修改全局配置，不动仓库级配置；用户名与邮箱都留空时不做修改。
- 选项 3 不覆盖已有的 `id_ed25519`；换密钥需自行处理旧文件。
- 已有 `Host github.com` 段时只就地补齐或修正 `HostName` / `Port`，不改段内其他行；没有该段才追加，已指向 `ssh.github.com:443` 时不改动。三项操作均可重复运行，不会重复生成密钥或追加重复配置。
- 非交互模式使用 `--check`、`--account` 或 `--ssh` 时不要求额外输入。写 SSH 配置前保存原配置；检测到链接路径或并发修改时停止。连通性测试要求已有主机密钥，首次信任需先在 SSH 工具中确认。
