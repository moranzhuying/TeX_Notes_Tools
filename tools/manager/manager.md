# manager.py

查看笔记工作区各仓库状态，并按明确范围初始化本地仓库、批量提交或推送。

`--status --json` 返回扫描根目录与逐仓状态，供面板读取。领先与落后基于本地跟踪引用；`last_fetch` 取自 `FETCH_HEAD` 修改时间，缺失时为 `null`，不主动联网。

## 用法

```text
python -X utf8 manager.py
python -X utf8 manager.py --status
python -X utf8 manager.py --commit-all --selection 1,2 --msg "chore(content): 更新笔记"
python -X utf8 manager.py --commit-all --push-only --selection 1,2 --yes
python -X utf8 manager.py --create-repo --selection 3
python -X utf8 manager.py --help
```

## 功能

| 操作 | 行为 |
|---|---|
| 状态 | 显示各仓库分支、改动与上游比较 |
| 批量本地提交 | 预览选定仓库，与 `--yes` 连用时执行本地提交 |
| 批量推送 | 用 `--push-only` 独立核查并推送已配置上游 |
| 本地初始化 | 只初始化明确选择的目录，补齐缺少的 `.gitignore` 与 `.gitattributes` |

编号用英文逗号分隔，也可写 `all`；留空取消。批量命令默认只预览，交互模式在完整预览结束后确认。批量操作先打印仓库完整路径与提交预览；任一项失败即停止后续操作并返回失败状态。初始化成功时报告新建或保留的 Git 配置文件。

## 行为

批量提交与推送调用统一提交工具；按仓库提交时该仓库全部改动都在范围内，只提交指定文件时使用 `commit.py --path`。初始化不暂存、不提交、不创建远程；远程地址、可见性与首次发布需另行设置和复核。已有工作树与 Git 仓库不进入新建候选。
