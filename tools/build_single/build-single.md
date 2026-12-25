# build_single.py

只读的单章隔离编译。从书仓库 `main.tex` 的导言区与章级 `\input` 清单生成临时单章入口，写到
`tmp/build/single/<书章标识>/<运行目录>/main.tex`，以书仓库根为工作目录调用 XeLaTeX；不改动仓库内文件。

## 运行方式

```bash
python -X utf8 WorkingTools/tools/build_single/build_single.py <书目录> --list
python -X utf8 WorkingTools/tools/build_single/build_single.py <书目录> --chapter <章目录或唯一子串>
python -X utf8 WorkingTools/tools/build_single/build_single.py <书目录> --chapter <章目录> --passes 2 --out <目录>
```

`<书目录>` 可以是 `Learning/LaTeXNotes` 下的目录名，也可以是书仓库路径；`--chapter` 取 `Content/` 下一级目录名
或其唯一子串。默认引擎 `C:\texlive\2025\bin\windows\xelatex.exe`，可用 `--engine` 指定。

## 命令行实际输出

```text
 1  1_Coverings   \chapter{覆叠}
 2  2_Groupoids   \chapter{群胚}
 ...

通过：Algebraic_Topology / 1_Coverings（第 1 章）
  第 1 遍：<运行目录>\pass-1.log，缺字符 0
  PDF：<运行目录>\pass-1.pdf
  第 2 遍：<运行目录>\main.log，缺字符 0
  PDF：<运行目录>\main.pdf
```

失败时首行显示 `失败：…`，并列出日志中以 `!` 开头的行（最多 8 条），退出码为 1。

## 各选项功能

| 选项 | 功能 |
|---|---|
| `book` | 书目录名或书仓库路径 |
| `--chapter` | 章目录名或唯一子串；不唯一时报错并列出候选 |
| `--list` | 只列 `main.tex` 接入的章（序号、目录、标题行），不编译 |
| `--passes` | XeLaTeX 轮数，默认 2 |
| `--engine` | XeLaTeX 可执行文件路径 |
| `--out` | 输出父目录，限工作区 `tmp/build` 内且在书稿目录外，每次分配新子目录 |
| `--json` | 输出章节清单或结构化编译结果 |

## 行为细节

- 读取 `main.tex` 中 `\begin{document}` 之前的导言区原样写入临时入口；跳过前置部分、标题页与目录。
- 只识别 `\begin{document}` 之后、`\appendix`/`\backmatter` 之前的活动章级
  `\input{./Content/<章目录>/index}` 行；注释行不计。`\part{...}` 处章序号重新从 1 计数。
- 临时入口在目标章之前写入 `\setcounter{chapter}{N-1}`，使章号、`\locref` 输出的章号与整书一致；
  章标题行（若 `main.tex` 在该 `\input` 前有 `\chapter{...}`）一并保留。
- 章内编号、定理/公式引用照常生成；指向其他章的引用会显示 `??`，因为其他章未参与本次编译。
- 每遍都须生成完整的日志和带 PDF 文件头的产物，日志不得出现行首 `!`。单独一遍只能预览，返回 incomplete 和退出码 1。诊断同时记录缺字符计数和进程退出码。
- 每次在运行目录写入 `build-result.json`，保存各遍的独立日志、PDF、终端输出及最终依赖记录。中途失败保留诊断，旧目录不参与判定。
