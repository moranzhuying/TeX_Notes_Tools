# new_note.py — 从模板新建笔记

不带参数进入交互引导；也可指定笔记名、模板和 Markdown 大纲。程序复制模板骨架、生成 TeX 目录，初始化 Git 并安装提交前钩子，默认首次提交；只有显式 `--push` 才创建远程并推送。`--dry-run` 只预览，不写入文件。

```bash
python new_note.py MyNote --outline outline.md --abbreviation ABC
python new_note.py MyNote --outline outline.md --abbreviation ABC --dry-run
python new_note.py MyNote --outline outline.md --intro --summary
```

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
| `--push` | 建 GitHub 远程并推送；不给只建本地仓库 |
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
- `record.md`：`TeX`、`印作`、`来源PDF`、`章级来源` 由工具从大纲与 `Source.md` 的「覆盖」条目算出；`PDF 页序号`、`印刷页码` 写 `待填写`；法文来源补 `原题：待填写`；证明与待核对写 `未检查`。字段与顺序照规范，缺依据的字段留空不删行。
- `Materials/C##/S##/review.md`：每行一目，十个审核阶段默认「未检查」。
- `<缩写>_Content.md`：**不在这里生成**，由 `.workbuddy/tools/book/content_catalog.py` 从台账算，本工具只调用它；找不到那个脚本时打印要跑的命令，不另写一份格式。

只补缺失：已存在的 `record.md`、`review.md`、`body.md`、`proof.md` 一律不动，可以反复跑。习题不计入正文资料。新书不复制模板 Materials 或 BOOK_Content.md，按自身大纲重建，避免模板样例污染。含来源材料的项目须保持私有。

`Source.md` 是书名、语言、版次/年份、出版社、PDF 标识与缩写；`record.md` 的 `来源PDF` 与 `章级来源` 就是从它的「覆盖」条目读出来的，改版次或换分册后要同步改它再重跑。`Materials/` 下的 body、proof、record、review、images 与截图随私有仓库入库，克隆可恢复。

## 给已有笔记补骨架

```bash
python new_note.py --materials Integral_Theory --dry-run   # 先看会补什么
python new_note.py --materials Integral_Theory             # 再补
```

补三类：每目缺的 `images/` 占位、每节缺的 `review.md`、以及重跑 `content_catalog.py` 刷新 `<缩写>_Content.md`。**不新建 `record.md`** —— 没有台账就不知道 TeX 路径，凭空补会把编号与正文绑错；这类缺口在输出里以 `!` 列出留给人工。缩写缺省时从 `<缩写>_Content.md` 文件名或 `Source.md` 的「项目资料标识」读。

`body.md` / `proof.md` 默认不补（有的书按写作流程第一次落盘时才建），要补加 `--drafts`。

不含 `Source.md` 的模板保持原层级流程。本功能不迁移已有笔记，不删除既有正文；历史材料后补。
