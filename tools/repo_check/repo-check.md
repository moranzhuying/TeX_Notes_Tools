# repo_check.py

只读检查仓库规范文件、误跟踪的编译产物和本机文件，并汇总未提交改动及上游状态。

## 用法

```bash
python repo_check.py                 # 巡检全部区域
python repo_check.py --area notes    # 只查笔记区：notes / template / tools / all
python repo_check.py --area tools --json  # 输出仓库状态、问题和提示
```

总面板选项 9。

## 检查项

| 检查 | 判据 | 归类 |
|---|---|---|
| `.gitignore` / `.gitattributes` | 文件是否存在 | 问题 |
| 编译产物被跟踪 | `git ls-files` 中出现 `.aux` `.log` `.out` `.toc` `.lof` `.lot` `.fls` `.fdb_latexmk` `.synctex.gz` `.xdv` `.listing` `.nav` `.snm` `.vrb` `.bbl` `.blg` `.dvi` | 问题 |
| 本机 / 运行文件被跟踪 | `*.conf`、`.cwl_source`、`.sensitive-words.txt`、`*_extract.json`、`notes_tree.json`、`progress_marks.json`、路径含 `__pycache__` | 问题 |
| 未提交改动 | 共用仓库状态模块的改动条目数 | 提示 |
| 上游 | 当前分支配置的上游及与本地跟踪引用的领先、落后数量 | 提示 |
| 无法读取 | 无法确认仓库根、Git 状态或索引 | 问题 |

「问题」使该仓库计入失败；「提示」只列出，不影响结论。

## 仓库从哪来

- **笔记区**使用 `manager/manager.conf` 的 `root`。未指定时使用工作区 `Learning/LaTeXNotes/`。
- **模板区**：工作区 `Learning/LaTeXTemplate/` 下各子目录。
- **工具区**检查 `WorkingTools/` 自身及其直接子仓库。
- 全部区域与管理器共用发现规则，另纳入工作区下含直接子仓库的其他区域。FETCH_HEAD 记录时间来自本地文件修改时间，未知时不推断远端状态。
- 候选包括 Git 仓库和链接工作树。仓库状态模块校验各目录确为自身工作树的根。

## 输出与退出码

每个仓库一行结论：通过，或「N 项问题」并逐条列出，提示项另起一行；末尾给出「巡检 N 个仓库：全部通过 ／ M 个存在问题」。

全部通过时返回 `0`。检查发现问题、区域名无效或未找到可巡检仓库时返回 `1`。

## 注意事项

- 全程只读，不改任何文件，也不执行任何 git 写操作。
- `*.conf` 一律视为本机配置，入库的模板应是 `*.conf.example`。
- 领先和落后依据本地上游引用。此工具不会向远端取数。
