# clean_aux.py

从 TeX 构建生成的 `.fls` 记录中查找同目录产物。确认后将清单中的文件移入工作区备份。默认保留 PDF。

## 用法

```bash
python clean_aux.py                  # 交互面板
python clean_aux.py --write          # 确认后移出列出的产物
python clean_aux.py --write --yes    # 至多 10 个产物时跳过交互确认
python clean_aux.py --with-pdf       # 预览中同时列出符合条件的 PDF
python clean_aux.py --area notes     # 只处理某区域：notes / template / tools / all
```

**不带任何参数才是交互面板**；只要给了参数就按命令行模式跑。`--area` 缺省为 `all`（整个工作区）。总面板选项 8 以无参数方式运行，即直接进交互面板。

## 产物类型

`.aux` `.log` `.out` `.toc` `.lof` `.lot` `.fls` `.fdb_latexmk` `.synctex` `.synctex.gz` `.bbl` `.blg` `.dvi` `.xdv` `.listing` `.nav` `.snm` `.vrb` `.idx` `.ind` `.ilg` `.run.xml`

加 `--with-pdf` 可纳入 `.pdf`。必须有同目录的构建记录。已被 Git 跟踪、无法确认跟踪状态或没有构建记录的文件都会保留。扫描时跳过 `.git`、`__pycache__`、`node_modules`、`.workbuddy` 和 `outputs` 等目录。

## 交互面板

面板先列出各目录的「文件数 · 占用 · 涉及的扩展名」，每组一个序号，末尾给合计。然后：

| 输入 | 含义 |
|---|---|
| `a` | 移出清单中的全部文件 |
| `1`、`1,3`、`2-4` | 移出所选目录组的文件 |
| `p` | 切换是否连 PDF 一起处理（切换后重新列表） |
| `notes` / `template` / `tools` / `all` | 换区域 |
| 回车 | 取消并退出 |

选定后，输入 `y` 确认。执行后可按回车重新扫描。

## 命令行模式

命令按目录分组列出每个文件的绝对路径。使用 `--write` 可移出清单中的所有文件。超过 10 个文件时，仍需交互确认。

## 退出码

`0` 表示预览结束、退出交互面板或移出全部选定文件。区域目录不存在、备份失败或有文件未能移出时返回 `1`。无效选项返回 `2`。命令行 `--write` 取消或无法读取确认时返回 `3`。

Qt 第 8 项在移出前显示当前清单中每个文件的绝对路径。默认取消，关闭通用确认提示也不会跳过此步骤。

## 注意事项

- 备份位于 `.workbuddy/backup/clean-aux/`，保留文件相对工作区的路径。移动前再次检查文件状态和 Git 跟踪状态。
- `notes`、`template`、`tools` 分别对应 `Learning/LaTeXNotes`、`Learning/LaTeXTemplate`、`WorkingTools`。`all` 扫描整个工作区。
