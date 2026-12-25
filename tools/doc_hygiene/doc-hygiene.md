# 文档卫生（doc_hygiene）

对象是 `checkpoint-*.md`、`AGENTS.md`、`项目规范.md`、`MEMORY.md`、各仓库 README 与
CHANGELOG。它管两件事：把失效引用修到能解析，把不合规的符号与赘语清掉；至于结论要不要删、
句子怎么合，它只列清单，不动手。

与 `doc_audit` 的分工：那个只读、报数、判通过；这个可以就地改，改前改后都校验结构。

## 用法

```
python -X utf8 WorkingTools/tools/doc_hygiene/doc_hygiene.py                  # 只检查
python -X utf8 WorkingTools/tools/doc_hygiene/doc_hygiene.py --fix            # 检查并修复
python -X utf8 WorkingTools/tools/doc_hygiene/doc_hygiene.py --watch --fix    # 常驻，改动即处理
python -X utf8 WorkingTools/tools/doc_hygiene/doc_hygiene.py --menu           # 交互菜单
python -X utf8 WorkingTools/tools/doc_hygiene/doc_hygiene.py --self-test      # 自检
```

面板选项 19 进入菜单，三档：只检查、检查并修复、常驻监听。常驻模式每 `--interval` 秒
（默认 2 秒）比对一次目标文件的 mtime 与大小，命中改动就只处理改动的那几份；空闲每
`--full-every` 秒（默认 600 秒）全量重扫一次，日志追加到 `.workbuddy/logs/doc_hygiene.log`。

`--with-daily` 把每日记忆一起扫，`--with-user` 把 `~/.workbuddy/refs` 与个人记忆一起扫。
默认都不扫：日报是过程记录，按现状校验路径只会得到一堆应当存在的历史引用。

## 会自动做的

- 符号徽记与 Emoji，连同它后面那一个空格删掉；行首缩进原本只为摆徽记时一并去掉，列表缩进保留。
- 失效引用：同名文件在库里唯一时改写为新位置；行内只有这一个引用时删整行。找不到替代的只报不改，
  因为把文件路径换成它的父目录会让句子读不通。
- 句首赘语（`值得注意的是` 一类）直接去掉。

## 只报不改的

`根因叙述`、`排查过程`、`已完成任务的过程叙述`、`箭头速记`、`碎片并列`、`临时待办`，
标成「待核实」。这些要判断句子还成不成立，脚本判不了，硬改会把结论改坏。

`项目规范.md` 与 `AGENTS.md` 不删行、不改措辞，只清符号与改路径；规范要改内容，走人工确认。

`CHANGELOG.md` 里的路径不校验仍在不在，它是历史记录，记的是当时的位置。

## 安全阀

改写前记录结构指纹：frontmatter 闭合行、`<!-- AUTO:* -->` 标记、标题层级、表格每行列数。
写回后重算，任何一项变化就整文件回滚并报「结构校验不过」。含「×」断开式敏感词的段落整段跳过。

## 判据细节

- 只查带扩展名的具体文件与已知根前缀（`.workbuddy/`、`WorkingTools/`、`outputs/` 等）的目录引用；
  `Summary/` 这类结构说明不算引用。
- 相对路径按文件自身所在目录逐级上溯解析，再按工作区根解析，最后用同名文件后缀匹配兜底，
  避免把 `refs/REF-*.md` 这种相对 `MEMORY.md` 的写法误判。
- 占位符（`<slug>`、`Cxx`、`xxx`、`YYYY`）与 `D:\a\b` 这类示例路径不查。
- 含「不存在」「已删」「旧版」「原先」的句子不查，它们本来就在说旧位置。

## 与其他工具的顺序

改完 `项目规范.md` 要跑 `python -X utf8 WorkingTools/tools/spec_sync/spec_sync.py --write` 同步
`.workbuddy/refs/REF-spec.md`，否则 `doc_audit` 的 `spec_copy` 一项会报分歧。收工前的体检仍是
`doc_audit.py`，它判通过才发布。
