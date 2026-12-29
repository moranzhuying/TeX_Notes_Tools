# 文档卫生（doc_hygiene）

`doc_hygiene` 面向 `checkpoint-*.md`、`AGENTS.md`、`项目规范.md`、`MEMORY.md`、各仓库 `README.md` 与 `CHANGELOG.md`，完成两件事：修复可解析的失效引用，清理不合规的符号与赘语。结论是否保留、句子如何合并只列清单交人工处理。

与 `doc_audit` 分工：`doc_audit` 只读报数并判断通过；`doc_hygiene` 可以就地改写，改前改后都校验结构。

## 用法

```text
python -X utf8 WorkingTools/tools/doc-hygiene/doc_hygiene.py                  # 只检查
python -X utf8 WorkingTools/tools/doc-hygiene/doc_hygiene.py --fix            # 检查并修复
python -X utf8 WorkingTools/tools/doc-hygiene/doc_hygiene.py --watch --fix    # 常驻，改动即处理
python -X utf8 WorkingTools/tools/doc-hygiene/doc_hygiene.py --menu           # 交互菜单
python -X utf8 WorkingTools/tools/doc-hygiene/doc_hygiene.py --self-test      # 自检
python -X utf8 WorkingTools/tools/doc-hygiene/doc_hygiene.py --fix --prune-checkpoints   # 删除过期检查点（单独 --prune-checkpoints 只报告）
```

面板选项 19 只做一次只读检查（`--root`）；检查并修复、常驻监听与交互菜单需在命令行加 `--fix`、`--watch`、`--menu`。常驻模式每 `--interval` 秒（默认 2 秒）比较目标文件的修改时间与大小，有变化时只处理改动文件；空闲时每 `--full-every` 秒（默认 600 秒）全量重扫，日志追加到 `.workbuddy/logs/doc_hygiene.log`。

`--with-daily` 同时扫描日报，`--with-user` 同时扫描 `~/.workbuddy/refs` 与个人记忆；默认都不扫描，日报作为历史记录会保留已失效的旧路径。

## 自动处理

- 删除符号徽记与 Emoji 及其后的一个空格；行首缩进仅用于摆放徽记时一并去掉，列表缩进保留。
- 失效引用：同名文件在库内唯一时改为新位置；行内只有该引用时删除整行。找不到替代的只报告，避免把文件路径替换为父目录后句子读不通。
- 句首赘语直接去掉。

## 只报告不修改

`根因叙述`、`排查过程`、`已完成任务的过程叙述`、`箭头速记`、`碎片并列`、`临时待办` 标为「待核实」，需要人工判断句子是否仍成立。`--prune-checkpoints` 单独使用只报告过期检查点；需与 `--fix` 合用（`--fix --prune-checkpoints`）才会删除，执行前会列出待处理项。

`项目规范.md` 与 `AGENTS.md` 不删行、不改措辞，只清理符号与修复路径；规范内容修改走人工确认。`CHANGELOG.md` 的历史路径不检查。

## 安全阀

修改前记录结构指纹：frontmatter 闭合行、`<!-- AUTO:* -->` 标记、标题层级与表格列数。写回后重新计算，任一项变化就回滚并报告结构校验失败。含敏感词断开形式的段落整段跳过。

## 判据与顺序

- 只检查带扩展名的具体文件与已知根前缀（`.workbuddy/`、`WorkingTools/`、`outputs/` 等）的目录引用，不把 `Summary/` 这类结构说明当引用。
- 相对路径按文件所在目录逐级上溯解析，再按工作区根解析，最后用同名文件后缀匹配兜底。
- 占位符（`<slug>`、`Cxx`、`xxx`、`YYYY`）与示例路径不检查；含「不存在」「已删」「旧版」「原先」的句子跳过。
- 修改 `项目规范.md` 后运行 `python -X utf8 WorkingTools/tools/spec_sync/spec_sync.py --write` 同步 `.workbuddy/refs/REF-spec.md`，再运行 `doc_audit.py` 复查。
