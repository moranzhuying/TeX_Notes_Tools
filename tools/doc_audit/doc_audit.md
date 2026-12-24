# 文档体检（doc_audit）

把 2026-11-27 文档整理时用的判据固化成一次可重跑的命令。面板选项 17，可直接跑：

```
python -X utf8 WorkingTools/tools/doc_audit/doc_audit.py
```

## 检查项

| 代号 | 查什么 | 判据 |
|---|---|---|
| `spec_copy` | `项目规范.md` 与 `.workbuddy/refs/REF-spec.md` | sha256 相同 |
| `limits` | `MEMORY.md` / `AGENTS.md` | ≤ 4000 / 8000 字符（注入上限） |
| `sty` | `preamble/` 样式组件组 | 主组 11 份（10 本笔记 + Math-Note）；其余模板各自成组 |
| `coverage` | README / CHANGELOG / Source / GLOSSARY / `<缩写>_Content.md` | 每本五项必备齐全 |
| `catalog` | 每份 `*_Content.md` | TeX 路径都存在；正文叶子全部入清单；条数与台账比对（不等只报警） |
| `dangling` | 活文档里的反引号引用 | `checkpoint-*.md` 在 `.workbuddy/`、`REF-*.md` 在 `refs/`（含 `~/.workbuddy/refs/`）、相对路径存在；旧档名按 `REF-checkpoint-rename.md` 映射放行 |
| `lag` | `CHANGELOG.md` | 落后最后一次提交 ≤ 30 天 |
| `record_fields` | `Learning/LaTeXNotes/*/Materials/**/record.md` | `待核对问题` 取 未检查/无/待核对：…/已裁决：…；`证明位置与待补事项` 取 未检查/（无）/待补：…/已回填：…/已复核 |
| `checkpoints` | `.workbuddy/checkpoints/*.md` | 七节齐全有序、≤100 行、抬头含「更新/状态/仓库」 |
| `readme_order` | 11 本笔记与 Exam 八门课程 README | 笔记五节序、课程四节序 |

退出码：无 `FAIL` 为 0，否则 1。`WARN` 不影响退出码。

## 口径（都是踩过的坑）

1. 排除 `backup/`、`_archive/`、`testbed/`、`cache/`、`tmp/`。
2. `checkpoint-*.md` 在 `.workbuddy/` 顶层，`REF-*.md` 在 `.workbuddy/refs/` 与 `~/.workbuddy/refs/`，分路径解析。
3. 仓库内 `README.md` / `CHANGELOG.md` / `Source.md` / `GLOSSARY.md` 一并扫描，不能只看 `.workbuddy/`。
4. 引用按唯一的（来源文件，目标名）对计数，不按行。
5. 每日日志 `.workbuddy/memory/*.md` 不扫：它是历史记录，引用随文件删除而失效属预期。
6. `REF-checkpoint-rename.md` 整份豁免；含「替代 / 并入 / 合并 / 已删 / 旧名 / 改名 / 归档 / 不是 / 旧版 / 不存在」的句子豁免。
7. `Learning/LaTeXNotes/<Book>/...`、`{a,b}.py`、`YYYY-MM-DD.md` 是写法示例，不当引用。

## 自检

```
python -X utf8 WorkingTools/tools/doc_audit/doc_audit.py --self-test
```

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
