# 文档体检（doc_audit）

从工作区根目录运行文档体检。

```
python -X utf8 WorkingTools/tools/doc_audit/doc_audit.py
```

## 检查项

单独执行 `--check review-bindings`，使用写作工作台的规则检查目录与审核行。可加 `--json` 或 `--csv <新文件>`。明细包括台账路径一致性、审核文件位置、同路径其他编号及处理建议。通过返回 0，存在待核对关联返回 1，读取失败返回 2。只读检查不迁移审核结论，常规文档体检不替代这项检查。

| 代号 | 查什么 | 判据 |
|---|---|---|
| `spec_copy` | `项目规范.md` 与 `.workbuddy/refs/REF-spec.md` | sha256 相同 |
| `limits` | `MEMORY.md` / `AGENTS.md` | ≤ 4000 / 8000 字符（注入上限） |
| `sty` | `preamble/` 样式组件组 | 主组动态覆盖所有带资料的笔记和 Math-Note，其余模板可独立维护 |
| `coverage` | README / CHANGELOG / Source / GLOSSARY / `<缩写>_Content.md` | 每本五项必备齐全 |
| `catalog` | 每份 `*_Content.md` | TeX 路径都存在；正文叶子全部入清单；条数与台账比对（不等只报警） |
| `dangling` | 活文档里的反引号引用 | `checkpoint-*.md` 在 `.workbuddy/`、`REF-*.md` 在 `refs/`（含 `~/.workbuddy/refs/`）、相对路径存在；旧档名按 `REF-checkpoint-rename.md` 映射放行 |
| `lag` | `CHANGELOG.md` | 落后最后一次提交 ≤ 30 天 |
| `record_fields` | `Learning/LaTeXNotes/*/Materials/**/record.md` | `待核对问题` 取 未检查/无/待核对：…/已裁决：…；`证明位置与待补事项` 取 未检查/（无）/待补：…/已回填：…/已复核 |
| `checkpoints` | `.workbuddy/checkpoints/*.md` | 七节齐全有序、≤100 行、抬头含「更新/状态/仓库」 |
| `readme_order` | 11 本笔记与 Exam 八门课程 README | 笔记五节序、课程四节序 |
| `template_docs` | 五套 LaTeX 模板的现行文档 | 核对本地链接与标题锚点、配置与入口、Python 脚本和选项、已淘汰的写法、术语和资料示例、现行变更记录 |

退出码：无 `FAIL` 为 0，否则 1。`WARN` 不影响退出码。

## 口径（都是踩过的坑）

1. 排除 `backup/`、`_archive/`、`testbed/`、`cache/`、`tmp/`。
2. `checkpoint-*.md` 在 `.workbuddy/` 顶层，`REF-*.md` 在 `.workbuddy/refs/` 与 `~/.workbuddy/refs/`，分路径解析。
3. 仓库内 `README.md` / `CHANGELOG.md` / `Source.md` / `GLOSSARY.md` 一并扫描，不能只看 `.workbuddy/`。
4. 引用按唯一的（来源文件，目标名）对计数，不按行。
5. 每日日志 `.workbuddy/memory/*.md` 不扫：它是历史记录，引用随文件删除而失效属预期。
6. `REF-checkpoint-rename.md` 整份豁免；含「替代 / 并入 / 合并 / 已删 / 旧名 / 改名 / 归档 / 不是 / 旧版 / 不存在」的句子豁免。
7. `Learning/LaTeXNotes/<Book>/...`、`{a,b}.py`、`YYYY-MM-DD.md` 是写法示例，不当引用。

## 单独检查模板

```text
python -X utf8 -B WorkingTools/tools/doc_audit/doc_audit.py --check template_docs
```

此项覆盖 `Learning/LaTeXTemplate/` 下的 Math-Note、Math-Article-Writing、Beamer-Presentation-Normal、Exam-Workbook、Teaching-Design-CPGE。报错包含工作区相对路径和行号。现行 Markdown 链接从文档所在目录解析。带仓库路径的共享工具在整个工作区中查找。

- 对当前文档核对链接文件名的大小写、标题锚点及明确写出的源码路径。图片示意应明确告知读者需要自行准备。题册引用相邻文章模板的共用组件属于有效引用。
- Python 命令以源码静态核对常见的参数声明和 `argv` 读取语句，检查期间不运行命令。外部链接不联网检查。如果 Math-Note 配有 GitHub `origin`，同时核对文章模板指向该项目的链接。
- Math-Note 的术语示例核对分区、表头和条目状态，资料示例核对 `record.md` 必填字段及状态词表，并检查 `review.md` 的列数和 TeX 路径。
- 现行变更记录的日期标题使用 `## [YYYY-MM-DD]`，并按日期倒序排列。使用 `新增`、`变更`、`修复`、`移除` 中实际需要的分类。归入 `## 历史记录` 的旧格式和旧路径保留。CPGE 可没有变更记录。

## 自检

```
python -X utf8 WorkingTools/tools/doc_audit/doc_audit.py --self-test
```

自检构造临时工作区，先验证正常模板和历史路径可通过，再逐项注入断链、无效锚点、参数拼写、旧入口、字段和格式问题，核对诊断。

构造一个干净的小仓（应零 `FAIL`），再逐项注入错误，要求各自命中：规范副本分叉、MEMORY 超限、
多出一份 sty、README 缺失、清单路径失效、悬空检查点引用、正文未入清单。

## 模型配置体检

`model_probe.py` 是同一目录下的配套脚本，替代已删除的 `outputs/_check_model_ids.py`：

```
python -X utf8 WorkingTools/tools/doc_audit/model_probe.py --list    # 站方 /v1/models 与配置对账
python -X utf8 WorkingTools/tools/doc_audit/model_probe.py --all     # 全部条目跑四项探针
```

只打印 id 与结果，不打印 apiKey。判读：400「模型已停用」或 id 不在清单里 = 死条目；
403 额度/风控 = 暂时不可用。
