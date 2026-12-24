# build_single.py

只读的单章隔离编译。从书仓库 `main.tex` 的导言区与章级 `\input` 清单生成临时单章入口，写到
`tmp/build/single/<book>-<chapter>/main.tex`，以书仓库根为工作目录调用 XeLaTeX；不改动仓库内文件。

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
  入口：<工作区>\tmp\build\single\Algebraic_Topology-1_Coverings\main.tex
  PDF：<工作区>\tmp\build\single\Algebraic_Topology-1_Coverings\main.pdf
  日志：! 行 0，缺字符 0
```

失败时最后一行改为 `失败：…`，并列出日志中以 `!` 开头的行（最多 8 条），退出码为 1。

## 各选项功能

| 选项 | 功能 |
|---|---|
| `book` | 书目录名或书仓库路径 |
| `--chapter` | 章目录名或唯一子串；不唯一时报错并列出候选 |
| `--list` | 只列 `main.tex` 接入的章（序号、目录、标题行），不编译 |
| `--passes` | XeLaTeX 轮数，默认 2 |
| `--engine` | XeLaTeX 可执行文件路径 |
| `--out` | 输出目录；默认 `tmp/build/single/<book>-<slug>` |

## 行为细节

- 读取 `main.tex` 中 `\begin{document}` 之前的导言区原样写入临时入口；跳过前置部分、标题页与目录。
- 只识别 `\begin{document}` 之后、`\appendix`/`\backmatter` 之前的活动章级
  `\input{./Content/<章目录>/index}` 行；注释行不计。`\part{...}` 处章序号重新从 1 计数。
- 临时入口在目标章之前写入 `\setcounter{chapter}{N-1}`，使章号、`\locref` 输出的章号与整书一致；
  章标题行（若 `main.tex` 在该 `\input` 前有 `\chapter{...}`）一并保留。
- 章内编号、定理/公式引用照常生成；指向其他章的引用会显示 `??`，因为其他章未参与本次编译。
- 每次运行只覆盖输出目录中的 `main.tex` 与编译产物；不在书仓库内写任何文件。
- 判据与整书一致：构建目录 `main.log` 不以 `!` 开头报错且 `main.pdf` 存在；缺字符数单独打印供核对。
