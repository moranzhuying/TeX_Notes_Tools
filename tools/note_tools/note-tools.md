# note_tools.py

单本笔记的工具入口：选择一本笔记后执行提交推送、切换习题编排模式，或补导引与小结。

## 用法

```bash
python note_tools.py
python note_tools.py --note <书> --action exercise
python note_tools.py --note <书> --action intro-summary --scope both --yes
```

总面板选项 7 进入本工具。仅补导引小结时显式加 `--yes` 可免确认。找不到指定笔记或子程序失败时返回非零状态。

## 笔记清单

笔记根目录优先取 `manager/manager.conf` 的 `root`（支持环境变量）；没有配置或目录不存在时使用工作区 `Learning/LaTeXNotes`。列表只收录子目录、含 `main.tex`、名称不以 `.` 或 `_` 开头、不含 `Archived` 且不在 `manager.conf` 的 `ignore` 名单中的笔记。每本后面显示 `git status --porcelain` 的条目数。

## 面板选项

| 选项 | 作用 | 修改范围 |
|---|---|---|
| 1 | 在笔记目录中运行该笔记的 `commit.py` | 由 `commit.py` 决定 |
| 2 | 在笔记目录中运行该笔记的 `setup_mode.py` | 由 `setup_mode.py` 决定 |
| 3 | 补导引与小结 | 新建缺失骨架并修改对应 `index.tex` |
| 0 | 返回笔记清单 | 不改动 |

选项 1、2 只切换工作目录后启动脚本；两个脚本依赖同目录的 `.git` 与 `Content/`，必须在笔记目录内运行。笔记缺少对应脚本时直接报错返回。

## 补导引与小结

先选范围：`1` 导引与小结（默认）、`2` 只加导引、`3` 只加小结。规则复用 `new_note.py` 的 `add_intro_summary()`：

- 按笔记现有结构推断层级，不从目录名或标题文字猜测；优先使用 `main.tex` 与正文中实际出现的章节命令，层数不符时按惯例映射。
- 导引只加在最外层，每章一个 `intro.tex`。
- 小结加在所有会产生目录的层，每层一个 `Summary/`（`index.tex`、`intro.tex`、`01_summary.tex`）；末层是 `.tex` 文件时不加。
- 对应 `\input` 插入该层 `index.tex`：导引在第一条 `\input` 前，小结在附录前或最后一条 `\input` 后。
- 只补缺失的内容，不覆盖已存在的文件与 `\input` 行，可重复运行。

流程先干跑后落盘：列出将新建的文件与将修改的 `index.tex`，输入 `y` 后写入；写入完成后提示改动尚未提交。

## 注意

- 选项 3 只处理 `Content/` 中已有结构；`Content/` 不存在或没有正文 `.tex` 时报错退出。
- 生成的是空骨架，每份保留一行 `%` 注释说明写作内容。
- 选项 3 不调用 `commit.py`，不会自动提交。
