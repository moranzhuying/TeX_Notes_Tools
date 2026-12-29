# watch_notes.py

定期检查一个笔记仓库的 Git 状态。监测仅保存工具自身的轮次与日志，不提交、不推送、不改写历史。

## 用法

```text
python -X utf8 watch_notes.py
python -X utf8 watch_notes.py --list
python -X utf8 watch_notes.py --dir example --once
python -X utf8 watch_notes.py --dir example --interval 60
```

`--once` 报告本轮改动数量后退出。仓库不可读时报告错误并返回失败状态。

## 选项

| 参数 | 行为 |
|---|---|
| `--dir` | 给出笔记仓库名或仓库根路径 |
| `--once` | 执行一轮检查 |
| `--fresh` | 从新一轮监测状态开始 |
| `--sync --once --path <路径>` | 通过统一提交工具同步明确选中的路径，可重复传入 `--path` |
| `--no-push` | 显式同步时只提交到本地 |
| `--prune-history --keep <数量>` | 预览独立的本地历史维护 |
| `--prune-history --keep <数量> --expect-head <完整提交号>` | 按预览执行本地历史维护 |
| `--clear-logs` | 只清理当前仓库的监测日志 |

## 行为

监测兼容读取旧监测状态，并接受旧命令的裁剪间隔参数；该参数不触发裁剪。显式同步使用普通推送并检查已配置上游。历史维护只操作本地分支的第一父链，执行前要求工作区干净；原历史保留在 `refs/workingtools/history-backups/<原提交号>`。维护不修改工作文件和暂存区，不过期其他引用的恢复记录，也不连接远程。
