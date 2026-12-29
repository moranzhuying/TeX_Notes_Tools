# new_note.py —— 从模板新建笔记

不带参数进入交互引导，也可直接指定笔记名、模板与 Markdown 大纲。程序复制模板骨架、生成 TeX 目录、初始化 Git 并安装提交前钩子，然后尝试首次提交；默认只建本地仓库。命令行加 `--push` 或在交互引导中确认推送，会创建公开 GitHub 仓库并推送。`--dry-run` 只预览，不写入文件。

以下命令均从工作区根运行：

```bash
python -X utf8 WorkingTools/tools/new_note/new_note.py my-note --outline outline.md --abbreviation ABC
python -X utf8 WorkingTools/tools/new_note/new_note.py my-note --outline outline.md --abbreviation ABC --dry-run
python -X utf8 WorkingTools/tools/new_note/new_note.py my-note --outline outline.md --abbreviation ABC --intro --summary
```

Qt 勾选「建好后申请公开发布」后先创建本地仓库，再列出待公开文件；输入完整账户名与仓库名并确认后才创建公开仓库并推送，取消后保留本地仓库。

## 参数

| 参数 | 作用 |
|---|---|
| `<笔记名>` | 要创建的笔记目录名，使用小写英文、数字与单连字符 |
| `--template <目录名>` | 指定模板；缺省取大纲头部 `template:` 或交互询问 |
| `--outline <文件>` | 按 Markdown 大纲生成 `Content/`；不提供时只建骨架 |
| `--levels <层级>` | 层级模式，覆盖大纲头部；可写预设名或命令序列 |
| `--abbreviation <缩写>` | 资料模式的书籍缩写，覆盖大纲头部 `abbreviation:` |
| `--intro` / `--summary` | 生成骨架时同时创建导引或小结，默认不建 |
| `--materials <笔记>` | 不建新笔记，为已有笔记补 `Materials/` 骨架（只补缺失） |
| `--drafts` | 与 `--materials` 合用，同时补 `body.md` / `proof.md` |
| `--push` | 创建公开 GitHub 仓库并推送；不提供时只建本地仓库 |
| `--dry-run` | 只预览将执行的动作，不写文件、不建仓库 |
| `--self-test` | 运行资料骨架自检 |

`--template`、`--outline`、`--levels`、`--abbreviation` 必须带值；笔记名是唯一的位置参数。

## 建书流程与模板检查

建书前核对 Git 身份、钩子与目录生成工具，随后在同卷的 `tmp/build` 中生成，成功提交后才移到目标位置；中断时可从输出查看现场或重试。首次提交前核对 Git 实际生效的 `pre-commit` 路径；`core.hooksPath` 或符号链接导致它偏离新仓库的 `.git/hooks/pre-commit`、已有钩子与模板不同，或钩子无法写入与启用时，建书停止并保留现场。检查入口或词表不可用时，钩子会阻止首次提交并停止发布。

模板检查命令：

```bash
python -X utf8 -B WorkingTools/tools/new_note/check_template.py
```

该命令在 `tmp/build/` 建立带大纲与无大纲的测试书，检查仓库文档、资料绑定、标题、版式与索引；测试书在自己的临时本地仓库中完成初始化提交，不创建远程。

## 导引与小结

`--intro` / `--summary` 让骨架按 Math-Note 模板带上导引与小结，默认都不带。交互模式会询问：`y` 都建、`i` 只建导引、`s` 只建小结。

- `Content/<层1>/intro.tex`：章导引，无编号标题加 `\phantomsection` 与 `\addcontentsline`。
- `Content/<层1>/Summary/`：章小结，包含 `index.tex`、`intro.tex` 与条目文件 `01_summary.tex`。
- `Content/<层1>/<层2>/Summary/`：节小结，标题降一级，条目使用 `\subsubsection`。

导引只加在最外层；小结加在所有会产生目录的层，末层 `.tex` 不加。新文件保留一行 `%` 注释说明该写什么。对应 `\input` 写入该层 `index.tex`：导引位于第一条 `\input` 前，小结位于附录前或最后一条 `\input` 后。已有笔记可经 `note_tools.py` 的「补导引与小结」批量补齐。

## 资料模式

模板含 `Source.md` 时启用资料骨架。缩写从 `--abbreviation`、大纲头部 `abbreviation:` 或交互输入获取，须按所选版本核定；以 ASCII 字母开头，可含数字、下划线与连字符，不从笔记名猜造，缺失时在写入前停止。

新书生成 `README.md`、`TOC.md`、`CHANGELOG.md`，沿用模板的 `GLOSSARY.md` 空表与 `Source.md` 来源骨架，并将资料标识写入 `Source.md`。主入口从 `starter.tex` 建立，保留编译配置、功能模块与提交、习题编排工具。按章大纲生成的书把章标题写在 `main.tex`；使用习题模式工具前按生成书的 `setup_mode.md` 核对结构。

编号与 md 写法以 `.workbuddy/refs/REF-content-materials.md` 为准，实现在同目录的 `materials.py`：

| 书上结构 | 写法 | 资料编号 |
|---|---|---|
| 章-节-目 | 大纲三层 | `C01/S01/N01` |
| 章-目（无节） | 大纲两层，或三层并在头部写 `direct: 1` | `C01/N01` |
| 章内附录 | 章下 `Appendix_<Title>` 子目录 | `C01/A01/N01` |
| 书级附录 | 顶层 `Appendix_<Title>` 节点 | `A01/N01` |

`direct: 1, 3` 的章号为顶层节点序号（从 1 起，不计附录），附录目录不补编号前缀。

生成的资料包括：

- `Materials/C##/S##/N##/images/`：来源截图目录，建时放 `.gitkeep`。
- `body.md`、`proof.md`：正文与证明草稿栏。
- `record.md`：TeX 路径与标题来自大纲；分册表可给来源路径，只有显式「覆盖」条目能提供原书章与笔记章的映射；页码待填，法文来源另留原题字段。
- `Materials/C##/S##/review.md`：每行一目，审核状态默认「未检查」。
- `<缩写>_Content.md`：由 `.workbuddy/tools/book/content_catalog.py` 生成；无大纲也生成空目录清单。新建前检查空白入口、术语骨架与生成器，生成失败时保留已写文件并停止初始化 Git。

已存在的 `record.md`、`review.md`、`body.md`、`proof.md` 一律保留；习题不计入正文资料。更改底本、版本或分册时更新 `Source.md` 并人工复核受影响台账；`--materials` 不覆盖既有记录。公开仓库前检查 `Materials/` 中截图、草稿与其他文件的公开权限。

## 为已有笔记补骨架

以下命令均从工作区根运行：

```bash
python -X utf8 WorkingTools/tools/new_note/new_note.py --materials Integral_Theory --dry-run
python -X utf8 WorkingTools/tools/new_note/new_note.py --materials Integral_Theory
```

补三类内容：每目缺少的 `images/` 占位、每节缺少的 `review.md`，以及重跑 `content_catalog.py` 刷新 `<缩写>_Content.md`。不新建 `record.md`；缺少台账会在输出中以 `!` 列出，交人工处理。缩写缺省时从 `<缩写>_Content.md` 文件名或 `Source.md` 的「项目资料标识」读取。`body.md` / `proof.md` 默认不补，需要时加 `--drafts`。不含 `Source.md` 的模板保持原层级流程；此功能不迁移已有笔记，也不删除既有正文。

## 大纲与台账往返检查

```bash
python -X utf8 -B WorkingTools/tools/new_note/roundtrip_check.py -v
```

可在 `-v` 前指定书名。默认打印逐书摘要，`-v` 列出明细；若导出为 `1_X.tex` 而实际唯一入口为 `1_X/index.tex`，记为目录型目。实际路径冲突、缺文件、缺台账或出现意外台账返回 1。
