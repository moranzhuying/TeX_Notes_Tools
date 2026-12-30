# 文档体检（doc_audit）

从工作区根目录运行文档体检：

```text
python -X utf8 WorkingTools/tools/doc_audit/doc_audit.py
```

## 检查项

| 代号 | 查什么 | 判据 |
|---|---|---|
| `spec_copy` | `项目规范.md` 与 `.workbuddy/refs/REF-spec.md` | SHA256 相同 |
| `limits` | `MEMORY.md` / `AGENTS.md` | 不超过 4000 / 8000 字符 |
| `sty` | `preamble/` 样式组件组 | 主组覆盖有资料的笔记与 Math-Note，其余模板可独立维护 |
| `coverage` | README / CHANGELOG / Source / GLOSSARY / `<缩写>_Content.md` | 每本五项齐全 |
| `catalog` | 每份 `*_Content.md` | TeX 路径存在；正文叶子全部入清单；条数与台账比对（不等只告警） |
| `dangling` | 活文档中的反引号引用 | 检查点在 `.workbuddy/`，`REF-*.md` 在 `refs/` 与 `~/.workbuddy/refs/`，相对路径存在；旧档名按 `REF-checkpoint-rename.md` 映射放行 |
| `lag` | `CHANGELOG.md` | 落后最后一次提交不超过 30 天 |
| `record_fields` | `Learning/LaTeXNotes/*/Materials/**/record.md` | `待核对问题` 与 `证明位置与待补事项` 使用规定词表 |
| `checkpoints` | `.workbuddy/checkpoints/*.md` | 七节齐全有序、不超过 100 行、抬头含「更新 / 状态 / 仓库」 |
| `readme_order` | 11 本笔记与 Exam 八门课程 README | 笔记五节序、课程四节序 |
| `template_docs` | 五套 LaTeX 模板的现行文档 | 核对本地链接与锚点、配置与入口、Python 参数、旧写法、术语与示例、变更记录 |
| `encoding` | 根文档、`.workbuddy/` 活文档与工具脚本、`WorkingTools/tools/` 与 `WorkingTools/src/` 文本文件 | UTF-8 无 BOM、LF；`.bat` 用 ASCII 与 CRLF，`.cmd` 用 ASCII 与 LF |
| `naming` | 两级 `.workbuddy` 的 REF、检查点、工具脚本与用户级 refs | REF 与检查点前缀固定，目录与文档 kebab-case，脚本 snake_case |
| `report_style` | `outputs/` 下标题含审计报告、复核报告、复验报告、推广结果报告且不含「历史」的 Markdown | H1 后前 6 行内有引用块元信息且含「日期」「状态」；必备五节齐全，出现 REF 标准节时按标准序排列；标题含「审计报告」且非复核报告时，`发现与处置` 内有 `编号 \| 级别 \| 发现与证据 \| 处置与验收 \| 状态` 表头 |
| `agents_commands` | `AGENTS.md` 的 `## 常用命令` 三列表 | 命令中的相对脚本路径存在，裸 `commit.py` 覆盖各笔记仓库；命令与预期提及的选项见于脚本源码，预期中的路径前缀与结果标记能在脚本源码或同目录文档中查到；无该节或表时跳过 |

退出码：无 `FAIL` 为 0，否则为 1；`WARN` 不影响退出码。

`--check review-bindings` 单独检查写作工作台的目录与审核关联，可配合 `--json` 或 `--csv <新文件>`；通过返回 0，存在待核对关联返回 1，读取失败返回 2。该检查只读，不迁移审核结论，也不替代常规文档体检。

## 口径

1. 排除 `backup/`、`_archive/`、`testbed/`、`cache/`、`tmp/`。
2. 检查点在 `.workbuddy/` 顶层，`REF-*.md` 在 `.workbuddy/refs/` 与 `~/.workbuddy/refs/`，按路径分别解析。
3. 仓库内 `README.md`、`CHANGELOG.md`、`Source.md`、`GLOSSARY.md` 一并扫描。
4. 引用按唯一的（来源文件，目标名）对计数，不按行计数。
5. 每日日志 `.workbuddy/memory/*.md` 不扫描，历史引用失效属预期。
6. `REF-checkpoint-rename.md` 整份豁免；含「替代、并入、合并、已删、旧名、改名、归档、不是、旧版、不存在」的句子豁免。
7. `Learning/LaTeXNotes/<Book>/...`、`{a,b}.py`、`YYYY-MM-DD.md` 属写法示例，不当引用。
8. `report_style` 扫描 `outputs/**/*.md`，排除 `skill-comparison/`、`书签方案/` 与 `workbench_*` 目录；标题含「历史」的报告不纳入。`agents_commands` 只做静态核对，不执行编译或提交命令。

## 模板专项检查

```text
python -X utf8 -B WorkingTools/tools/doc_audit/doc_audit.py --check template_docs
```

检查范围包括 `Learning/LaTeXTemplate/` 下的 Math-Note、Math-Article-Writing、Beamer-Presentation-Normal、Exam-Workbook 与 Teaching-Design-CPGE。报错含工作区相对路径与行号；现行 Markdown 链接从文档所在目录解析，带仓库路径的共享工具在整个工作区查找。

- 核对链接文件名大小写、标题锚点与显式源码路径；图片示意须说明读者需自行准备；题册引用相邻文章模板的共用组件属于有效引用。
- Python 命令通过源码静态核对参数与 `argv` 读取语句，不实际运行；外部链接不联网检查。Math-Note 配有 GitHub `origin` 时核对文章模板指向该项目的链接。
- 核对 Math-Note 的术语示例分区、表头与条目状态；核对资料示例的 `record.md` 字段与状态词表，并检查 `review.md` 列数与 TeX 路径。
- 变更记录使用 `## [YYYY-MM-DD]` 日期标题并按日期倒序，类别取实际需要的「新增、变更、修复、移除」；旧体例记录同样并入日期与分类，不留 `## 历史记录`。变更记录只校验日期与分类结构，不把其中的历史路径、旧入口与旧命令当作现行说明检查。CPGE 可没有变更记录。

## 自检与模型配置体检

```text
python -X utf8 WorkingTools/tools/doc_audit/doc_audit.py --self-test
python -X utf8 WorkingTools/tools/doc_audit/model_probe.py --list
python -X utf8 WorkingTools/tools/doc_audit/model_probe.py --all
```

`--self-test` 构造干净临时仓并逐项注入断链、无效锚点、参数拼写、旧入口、字段和格式问题，核对零 `FAIL` 与诊断命中。`model_probe.py` 只打印模型 id 与结果，不打印 apiKey；400 或清单中不存在的 id 视为失效条目，403 额度或风控为暂时不可用。
