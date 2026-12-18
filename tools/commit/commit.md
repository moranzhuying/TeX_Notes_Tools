# commit.py

一键提交并推送到 GitHub。提交信息遵循 Conventional Commits 1.0.0，脚本强制校验。

## 运行

```bash
python commit.py "feat(terms): 补入 12 条待终审条目"
python commit.py "fix(content): 改正常数 3 的笔误" -y
python commit.py "fix(content): 改正常数 3 的笔误" --dry-run
python commit.py "docs(readme): 删除目录树并改指台账" --log auto
python commit.py "docs(readme): 删除目录树并改指台账" --log config
python commit.py "docs(readme): 删除目录树并改指台账" --path README.md
python commit.py --help
```

提交信息格式：

```
<type>(<scope>): <描述>

[可选正文]
```

- `type` 取九类之一：`feat` 新增内容或能力；`fix` 修正错误；`docs` 只动说明文档；`refactor` 重排不改语义；`style` 纯格式；`chore` 常规维护；`build` 编译与样式配置；`test` 测试与验收；`revert` 回退。
- `scope` 可省，小写英文：`terms`、`content`、`materials`、`docs`、`tex`、`tooling`、`toc`、`source` 等。
- 描述用中文祈使句，句末不加标点；整条标题不超过 72 字符；有正文时标题与正文之间空一行。
- 破坏性变更在 scope 后加 `!`，如 `refactor(tex)!: 调整定理计数器`。
- 不匹配格式时脚本拒绝提交并打印示例；应急可加 `--no-lint` 跳过校验。

## 选项

| 选项 | 功能 |
|---|---|
| （位置参数）`"<type>(<scope>): <描述>"` | 提交说明；省略则用默认的 `chore(content): 更新笔记` |
| `-y` | 跳过提交前的 `[y/N]` 确认（脚本化调用时使用） |
| `--dry-run` | 只列出将要提交的文件与提交说明，不执行任何 git 操作 |
| `--log config` | 提交前把描述写入 `CHANGELOG.md` 的「tex 配置调整」 |
| `--log content` | 同上，写入「正文内容调整」 |
| `--log auto` | 按 type/scope 自动判断写入哪一节 |
| `--path <路径>` | 只提交指定路径，可重复；不给则暂存工作区全部改动 |
| `--no-lint` | 跳过提交信息格式校验（仅应急） |
| `--check` | 只跑本机信息扫描、不提交，命中时以非 0 退出。供 `pre-commit` 钩子调用，绕开本脚本直接 `git commit` 也能拦下 |
| `-h` / `--help` | 显示用法 |

## 执行后在命令行窗口看到的内容

**正常提交**（提交前列出改动，便于核对）：

```
将要提交 3 个文件的改动：
   M Content/1_Topological_Structures/1_Open_sets.tex
   M CHANGELOG.md
  ?? commit.md

提交说明：feat(content): 补充开集的定义

确认提交并推送？[y/N] y

==> 暂存工作区全部改动
==> 提交：feat(content): 补充开集的定义
==> 推送到 GitHub
完成，已推送。
```

**提交说明不符合约定**：

```
[错误] 提交说明不符合约定：标题不符合 <type>(<scope>): <描述>，须用英文半角冒号加空格

提交信息格式（Conventional Commits 1.0.0）：
  ...
```

**没有改动**：

```
没有改动，无需提交。
```

**推送失败**（已自动重试，仍不通）：

```
==> 推送到 GitHub
    …等待 3 秒后重试（第 1 次）
    …等待 6 秒后重试（第 2 次）
    …尝试备选通道：改用 22 端口
[警告] 连接超时或被拒 —— 检查网络；若使用代理，请确认 git 的 http.proxy 设置。

本地提交已成功，仅未推送到远程。
网络恢复后单独运行下面这条命令即可：
  git push
```

**不是 git 仓库**：

```
[错误] 不是 git 仓库，或 git 不可用：
  fatal: not a git repository ...
```

## 推送失败的自动处理

推送失败时脚本按下列顺序处理，不需要人工干预：

1. **自动重试两次**，间隔 3 秒、6 秒（应对网络抖动）；
2. **尝试备选通道**——若远程是 SSH 地址，改用 **22 端口**重试一次（两个端口互补）；
3. **归类报错并给出针对性建议**：

| 报错特征 | 提示 |
|---|---|
| `Permission denied` / `publickey` | 认证失败——SSH 密钥未被接受，检查密钥与连通性 |
| `Could not resolve` | 域名解析失败——检查网络与 DNS |
| `timed out` / `connection refused` | 连接超时或被拒——检查网络，确认 `http.proxy` 设置 |
| `No configured push destination` | 未配置远程仓库——先 `git remote add origin <地址>` |
| `Repository not found` | 仓库不存在或无权限——检查仓库名与账户 |
| `non-fast-forward` / `rejected` | 远程有新提交——先 `git pull --rebase` 再推送 |

若全部失败，脚本明确告知**本地提交已成功**，只需在恢复网络后单独执行 `git push`。

## 行为

1. 处理 `--check`：供 git 钩子调用，只扫描暂存区本机信息，不提交
2. 切换到脚本所在目录，解析选项并校验提交说明（`--no-lint` 可跳过）
3. 用 `git status --porcelain` 检查改动，无改动则直接退出；给了 `--path` 时只看指定路径
4. 列出将要提交的文件与提交说明
5. 若指定 `--log`，先把描述写入 `CHANGELOG.md`
6. 请求确认（`-y` 可跳过）
7. 暂存（全部改动或 `--path` 指定项），随后做敏感信息扫描，再执行 `git commit` 与 `git push`

推送走 SSH（GitHub 443 端口）。

**提交失败与推送失败分开处理**：前者说明改动未被记录，后者说明改动已提交但未上传，脚本会明确提示哪一种，并给出补救命令。

## 与 CHANGELOG 联动

`--log` 会把提交说明写入 `CHANGELOG.md`，格式与手工维护的一致：

- 只写冒号后的**裸描述**，去掉 `type(scope):` 前缀；正文不进 CHANGELOG。
- 自动定位到当天的日期小节；当天没有则新建，**按日期倒序**插在合适位置。
- 同一天多次提交，自动编号为「第 N 次提交」。
- 描述中的**分号**（`;` 或 `；`）会拆成多个列表项。

```bash
# 写入「正文内容调整」，生成两条列表项
python commit.py "fix(terms): 修正三条页码;补两条引句" --log content

# 自动判断：type 为 docs/build/style/test，或 scope 属于配置域 → 配置节；否则 → 内容节
python commit.py "docs(readme): 精简目录说明" --log auto
python commit.py "feat(content): 补写第 4 章第一节" --log auto
```

`auto` 分类规则：`docs`、`build`、`style`、`test` 一律进「tex 配置调整」；其余类型看 scope，scope 属于 `tex`、`structure`、`docs`、`readme`、`changelog`、`toc`、`source`、`tooling`、`tools`、`build`、`setup`、`config` 时进配置节，否则进「正文内容调整」。判断不准时显式指定 `config` 或 `content`。
