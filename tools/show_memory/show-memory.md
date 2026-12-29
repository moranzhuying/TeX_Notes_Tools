# show_memory.py

查看工作记录：列出 `.workbuddy/memory/` 中按日期归档的日志与长期记忆 `MEMORY.md`，按需打印内容。全程只读，已从总面板移除，需要时单独运行。

## 用法

```bash
python show_memory.py            # 列出全部记录与大小
python show_memory.py --list     # 只列文件名
python show_memory.py --last 3   # 查看最近 3 天
python show_memory.py <日期>     # 查看某一天，格式 YYYY-MM-DD，可带或不带 .md
python show_memory.py 2          # 按列表编号查看
python show_memory.py MEMORY     # 查看长期记忆
```

记录目录固定为工作区下的 `.workbuddy/memory/`，只读取其中的 `*.md`。

## 输出规则

不带参数时先打印记录目录，再逐行显示「序号 · 文件名 · 字节数」，末行给出用法提示。列表按文件名倒序排列，`MEMORY.md` 位于最前，其后日期由新到旧；序号用于 `python show_memory.py <编号>`。

- `--last N` 按日期取最近 N 份，不含 `MEMORY.md`；N 缺省或不是数字时按 1 处理。
- 直接给出日期（`YYYY-MM-DD` 或带 `.md` 的文件名）打印对应文件。
- 给出数字按列表序号取；给出 `MEMORY` 打印长期记忆。
- 每份内容前显示文件名与字节数标题；正文原样输出，不截断、不转换，Markdown 不渲染。

## 退出码与注意

`0` 表示正常；`1` 表示记录目录不存在或关键词没有匹配记录。记录目录不存在时直接报错退出，不创建目录。本工具不解析记录内容，不做汇总或检索。
