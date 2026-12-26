# new_note.py — 从模板新建笔记

不带参数进入交互引导，也可指定笔记名、模板和 Markdown 大纲。程序复制模板骨架、生成 TeX 目录，初始化 Git 并安装提交前钩子，然后尝试首次提交。默认只建本地仓库。命令行加 `--push` 或在交互引导中确认推送，会创建公开的 GitHub 仓库并推送。`--dry-run` 只预览，不写入文件。

```bash
python new_note.py my-note --outline outline.md --abbreviation ABC
python new_note.py my-note --outline outline.md --abbreviation ABC --dry-run
python new_note.py my-note --outline outline.md --abbreviation ABC --intro --summary
```

Qt 勾选「建好后申请公开发布」后，先创建本地仓库，再列出待公开的文件。只有输入完整的账户名和仓库名并确认，才创建公开仓库并推送核对过的提交。取消后保留本地仓库。

## 模板兼容性检查

新建书目录用小写英文、数字和单连字符。现有书名及章节结构保持原样。建书先核 Git 身份、钩子与目录生成工具，随后在同卷的 tmp/build 中生成，成功提交后才移到目标位置。中断时可根据输出查看生成现场或重试。公开发布还需检查文件列表并在终端输入完整账号与仓库名，取消后保留本地仓库。

首次提交前会核对 Git 实际生效的 `pre-commit` 路径。`core.hooksPath` 或符号链接使其偏离新仓库的 `.git/hooks/pre-commit`、已有钩子与模板内容不同，或钩子无法写入及启用时，建书停止并保留现场。检查入口或词表不可用时，钩子会阻止首次提交，建书流程随即停止发布。

从工作区根目录运行 `python -X utf8 -B WorkingTools/tools/new_note/check_template.py`。该命令在 `tmp/build/` 分别建立带大纲和无大纲的测试书，检查仓库文档、资料绑定以及标题、版式和索引。每本测试书会在自己的临时本地仓库中完成一次初始化提交，不创建远程或推送。

## 参数

| 参数 | 作用 |
|---|---|
| `<笔记名>`（位置参数） | 要创建的笔记目录名 |
| `--template <目录名>` | 用哪个模板；缺省时取大纲头部 `template:` 或交互询问 |
| `--outline <文件>` | Markdown 大纲，按它生成 `Content/`；不给则只建骨架 |
| `--levels <层级>` | 层级模式，覆盖大纲头部；可写简写名（`textbook` 等）或命令序列 |
| `--abbreviation <缩写>` | 资料模式的书籍缩写，覆盖大纲头部 `abbreviation:` |
| `--intro` / `--summary` | 生成骨架时一并建导引 / 小结，默认都不建 |
| `--materials <笔记>` | 不建新笔记：给已有笔记补 `Materials/` 骨架（只补缺失） |
| `--drafts` | 与 `--materials` 合用，连 `body.md` / `proof.md` 一起补 |
| `--push` | 创建公开的 GitHub 仓库并推送。事先核对所有拟公开文件的权限。不给只建本地仓库 |
| `--dry-run` | 只预览将执行的动作，不写文件、不建仓库 |
| `--self-test` | 跑资料骨架的自检（合成一本小书，验编号、字段、幂等） |

`--template`、`--outline`、`--levels`、`--abbreviation` 都要跟一个值；笔记名是唯一的非选项参数。

## 导引与小结（可选）

`--intro` / `--summary` 让骨架按 Math-Note 模板的既有约定带上这两样，默认都不带。交互式引导会问一句（`y` 都建 / `i` 只建导引 / `s` 只建小结）。

- `Content/<层1>/intro.tex`：本章导引，无编号标题 ＋ `\phantomsection` ＋ `\addcontentsline`。
- `Content/<层1>/Summary/`：本章小结，`index.tex` ＋ `intro.tex`（导引）＋ `01_summary.tex`（条目）。
- `Content/<层1>/<层2>/Summary/`：本节小结，标题降一级（`\subsection{本节小结}`，条目用 `\subsubsection`）。

**导引只加在最外层**（章 / 节）；**小结加在所有会产生目录的层**——末层是 `.tex` 文件，不加。小结自己占下一级的编号标题，内部导引与条目再降一级（带 `*` 与不带 `*` 区分）。每份新文件里留一行 `%` 注释写「这一节该写什么」，不占版面、不进目录。

对应的 `\input` 插进该层 `index.tex`：导引在第一条 `\input` 之前（开头的注释行留在最上面），小结在附录之前（没有附录就接在最后一条 `\input` 之后）。

已有的笔记要在事后补，走工具面板的「笔记工具」（`note_tools.py`）→「补导引与小结」：扫描 `Content/` 现有结构、按内容推断层级命令，只补缺、不覆盖，可以反复跑。

## 资料模式

模板含 `Source.md` 时启用资料骨架。缩写从 `--abbreviation`、大纲头部 `abbreviation:` 或交互输入获取，须由用户按所选版本核定；使用 ASCII 字母开头，可含数字、下划线与连字符。不从笔记名猜造书籍缩写，缺缩写在写入前停止。

新书按自己的书名生成 `README.md`、`TOC.md` 和 `CHANGELOG.md`，沿用模板的 `GLOSSARY.md` 空表与 `Source.md` 来源骨架，并将资料标识写入 `Source.md`。从 `starter.tex` 建立主入口，保留编译配置、功能模块与提交和习题编排工具。模板的前言、例题、习题集、插图、测试、材料样例与变更历史留在模板仓库。

按章大纲生成的书把章标题写在 `main.tex`。习题模式工具要求章标题由章入口持有，使用前按生成书稿的 `setup_mode.md` 核对并整理结构。

编号与 md 的写法只认 `.workbuddy/refs/REF-content-materials.md`，实现在同目录的 `materials.py`。三种结构各有编号形态：

| 书上结构 | 写法 | 资料编号 |
|---|---|---|
| 章-节-目 | 大纲三层 | `C01/S01/N01` |
| 章-目（该章无 §） | 大纲两层，或三层并在头部写 `direct: 1` | `C01/N01` |
| 章内附录 | 该章下的 `Appendix_<Title>` 子目录 | `C01/A01/N01` |
| 书级附录 | 顶层 `Appendix_<Title>` 节点 | `A01/N01` |

`direct: 1, 3` 里的章号是顶层节点序号（1 起，不计附录）。附录目录不补编号前缀。

建出来的东西：

- `Materials/C##/S##/N##/images/`：来源截图目录，建时放一个 `.gitkeep` 占位。
- `body.md`、`proof.md`：正文草稿与证明稿的「首次完整输出 / 最终采用稿」两栏。
- `record.md` 的 TeX 路径和标题来自大纲。分册表可提供来源路径，只有显式「覆盖」条目能提供原书章与笔记章的映射。页码待填，法文来源另留原题字段。
- `Materials/C##/S##/review.md` 每行一目，审核状态默认「未检查」。
- `<缩写>_Content.md` 由 `.workbuddy/tools/book/content_catalog.py` 生成。无大纲也会生成空目录清单。新建前检查空白入口、术语骨架和生成器，生成失败时保留已写文件并停止初始化 Git。

已存在的 `record.md`、`review.md`、`body.md`、`proof.md` 一律保留。习题不计入正文资料。

更改底本、版本或分册时，更新 `Source.md` 并人工复核受影响的台账。`--materials` 不会覆盖既有记录。公开仓库前检查 `Materials/` 中截图、草稿和其他文件的公开权限。

## 给已有笔记补骨架

```bash
python new_note.py --materials Integral_Theory --dry-run   # 先看会补什么
python new_note.py --materials Integral_Theory             # 再补
```

补三类：每目缺的 `images/` 占位、每节缺的 `review.md`、以及重跑 `content_catalog.py` 刷新 `<缩写>_Content.md`。**不新建 `record.md`** —— 没有台账就不知道 TeX 路径，凭空补会把编号与正文绑错；这类缺口在输出里以 `!` 列出留给人工。缩写缺省时从 `<缩写>_Content.md` 文件名或 `Source.md` 的「项目资料标识」读。

`body.md` / `proof.md` 默认不补（有的书按写作流程第一次落盘时才建），要补加 `--drafts`。

不含 `Source.md` 的模板保持原层级流程。本功能不迁移已有笔记，不删除既有正文；历史材料后补。

## 复核大纲与台账往返

从工作区根目录运行 `python -X utf8 -B WorkingTools/tools/new_note/roundtrip_check.py -v`。
也可在 `-v` 前给书名。默认打印逐书摘要，`-v` 列出各类全部明细。若导出为
`1_X.tex`、实际唯一入口为 `1_X/index.tex`，记作目录型目。有效的节或附录级
台账和有标记的原书附录栏目占位单列。实际路径冲突、缺文件、缺台账或意外台账返回 1。
