# outline_tool.py

创建、导出与校验大纲 Markdown。`new_note.py` 按大纲建立笔记骨架，本工具负责生成与核对大纲本身。

## 用法

以下命令均从工作区根运行：

```bash
python -X utf8 WorkingTools/tools/outline_tool/outline_tool.py
python -X utf8 WorkingTools/tools/outline_tool/outline_tool.py --check <大纲.md>
python -X utf8 WorkingTools/tools/outline_tool/outline_tool.py --check <大纲.md> --write-levels
python -X utf8 WorkingTools/tools/outline_tool/outline_tool.py --export <笔记目录> [输出.md]
python -X utf8 WorkingTools/tools/outline_tool/outline_tool.py --from-text <清单.txt> [输出.md]
python -X utf8 WorkingTools/tools/outline_tool/outline_tool.py --from-text <清单.txt> --levels textbook
```

总面板选项 6 进入本工具。

## 面板

| 选项 | 作用 |
|---|---|
| 1 | 新建大纲：逐行输入 `目录名 | 中译名`（中译可省），缩进表示层级，单独一行 `END` 结束；推断 `levels:` 后写为 Markdown |
| 2 | 从现有笔记导出大纲 |
| 3 | 校验大纲 Markdown，并预览将生成的文件 |
| 0 | 退出 |

## 三种入口

**新建**：读取缩进清单并转换为大纲 Markdown，头部 `---` 块写入 `levels:`，填写笔记名时另写 `name:`；正文用 Markdown 标题表示层级。输出后列出将生成的文件数、前若干路径，并给出可用的 `new_note.py` 命令。默认输出到 `<工作区>/<笔记名>.md`，笔记名留空时为 `outline.md`。

**导出**：读取 `main.tex` 中 `\mainmatter` 与 `\backmatter` 之间（找不到时用全文）的「标题命令加 `\input`」对，按 `\input` 形状递归构建目录树，并读取各层中译名。

- 顶层命令取自 `main.tex`，其余层按 LaTeX 章节命令的固定次序顺延。
- 被 `%` 注释掉的章仍纳入结果并单独提示条数，因为它们通常是尚未写出的章。
- 中译名读不到时只写目录名，并在末尾汇总缺少处数。
- 单个静态输入命令后带额外排版字符时保留目录项并提示核对原行；章内 `5_Appendix` 等存量目录保留数字前缀，资料编号按附录计算。
- 用 `python -X utf8 WorkingTools/tools/new_note/roundtrip_check.py` 核对大纲往返。目录型目以及只存在于台账中的节级、附录级记录单列；目级编号缺失、无法解释的路径差异或同路径缺文件返回 1，未找到指定书返回 2。导出结果只供核对，不能直接用于重建目录型目。
- 写入后立即回读校验，导出的 Markdown 必须能重新解析出同一份文件清单。

**校验**：核对 `levels:` 与标题层数是否一致；缺失或冲突时按结构推断并说明依据，然后列出元信息、层级模式、顶层节点数及将生成的完整文件清单。

## 层级模式

`levels:` 写由外到内的章节命令序列，`-` 表示该层只作分组、不产生标题命令；也可写预设名 `textbook`、`textbook-part`、`two-level`、`article`、`grouped`。解析、推断与写回由 `new_note.py` 提供，两个脚本共享规则。

## 退出码与注意

- `0` 正常；`1` 校验未通过、找不到输入或解析失败。
- 命令行模式不弹提问，只给结论与修改方式；只有 `--write-levels` 会改动 Markdown。
- `--export` 与 `--from-text` 省略输出路径时，分别写入 `<工作区>/<笔记名>_outline.md` 与 `<工作区>/outline.md`。
- 导出的是「计划」而非当前磁盘现状：注释掉的章、未写标题的目录都会出现，导入前需人工核对 `levels:`。
