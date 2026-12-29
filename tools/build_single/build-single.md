# build_single.py

只读的单章隔离编译工具。从书仓库 `main.tex` 的导言区和活动章级 `\input` 清单生成临时入口，写入 `tmp/build/single/<书章标识>/<运行目录>/main.tex`，以书仓库根为工作目录调用 XeLaTeX，不改动仓库文件。

## 用法

```bash
python -X utf8 WorkingTools/tools/build_single/build_single.py <书目录> --list
python -X utf8 WorkingTools/tools/build_single/build_single.py <书目录> --chapter <章目录或唯一子串>
python -X utf8 WorkingTools/tools/build_single/build_single.py <书目录> --chapter <章目录> --passes 2 --out <目录>
```

`<书目录>` 可以是 `Learning/LaTeXNotes` 下的目录名或书仓库路径。`--chapter` 接受 `Content/` 下一级目录名或其唯一子串，不唯一时报错并列出候选。默认引擎为 `C:\texlive\2025\bin\windows\xelatex.exe`，可用 `--engine` 覆盖。

## 选项

| 选项 | 功能 |
|---|---|
| `book` | 书目录名或书仓库路径 |
| `--chapter` | 章目录名或唯一子串；不唯一时报错 |
| `--list` | 只列 `main.tex` 接入的章（序号、目录、标题行），不编译 |
| `--passes` | XeLaTeX 轮数，默认 2 |
| `--engine` | XeLaTeX 可执行文件路径 |
| `--out` | 输出父目录，限于工作区 `tmp/build` 内且位于书稿目录外，每次分配新子目录 |
| `--json` | 输出章节清单或结构化编译结果 |

## 行为

- 原样复制 `main.tex` 中 `\begin{document}` 之前的导言区，跳过前置部分、标题页与目录。
- 只识别 `\begin{document}` 之后、`\appendix` 或 `\backmatter` 之前的活动章级 `\input{./Content/<章目录>/index}` 行；注释行不计。遇到 `\part{...}` 时章序号从 1 重新计数。
- 在目标章之前写入 `\setcounter{chapter}{N-1}`，保留 `main.tex` 位于该 `\input` 前的 `\chapter{...}` 标题行，使章号与整书一致。
- 章内编号、定理与公式引用正常生成；跨章引用因其他章未参与编译显示为 `??`。
- 每遍必须生成完整日志和有效 PDF，日志不得出现行首 `!`。单遍运行只作预览，返回 incomplete 和退出码 1；诊断记录缺字符数与进程退出码。
- 每次在运行目录写 `build-result.json`，保存各遍日志、PDF、终端输出与最终依赖记录。中途失败保留诊断，旧目录不参与判定。
