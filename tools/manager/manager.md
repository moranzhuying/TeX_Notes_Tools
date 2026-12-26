# manager.py

查看笔记工作区的仓库状态，按明确范围初始化本地仓库、批量提交或推送。

`--status --json` 返回扫描根目录和逐仓状态，供面板读取。领先和落后基于本地跟踪引用。`last_fetch` 取自 FETCH_HEAD 修改时间，缺失时为 null，不主动联网。

## 运行

```text
python -X utf8 manager.py
python -X utf8 manager.py --status
python -X utf8 manager.py --commit-all --selection 1,2 --msg "chore(content): 更新笔记"
python -X utf8 manager.py --commit-all --push-only --selection 1,2 --yes
python -X utf8 manager.py --create-repo --selection 3
```

## 实际输出

批量操作先打印仓库完整路径及提交预览。执行时遇到一项失败会停止后续操作，并返回失败状态。初始化成功时报告新建或保留的 Git 配置文件。

## 各选项

| 选项 | 行为 |
|---|---|
| 状态 | 显示各仓库分支、改动、与上游的比较 |
| 批量本地提交 | 预览选择的仓库，与 `--yes` 一起执行本地提交 |
| 批量推送 | 用 `--push-only` 独立核查和推送已配置的上游 |
| 本地初始化 | 只初始化明确选择的目录并补齐缺少的 `.gitignore` 和 `.gitattributes` |

编号用逗号分隔，也可显式填 `all`。空白取消。批量命令默认只预览。交互模式在完整预览结束后询问是否执行。

## 行为细节

批量提交和推送调用统一的提交工具。按仓库选择提交时，该仓库的全部改动都在提交范围内。仅提交指定文件时使用 `commit.py --path`。

初始化不暂存、不提交、不创建远程。远程地址、可见性及首次发布需要单独设置和复核。已有工作树和 Git 仓库不会进入新建候选。
