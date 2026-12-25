# 术语（terms）

术语层的面板入口。解析与判据在 `.workbuddy/tools/terms/`（`terms_core.py` 为唯一解析器，
`health.py` 为统一体检）；本目录只放入口，判定逻辑不复制。

```
python -X utf8 WorkingTools/tools/terms/terms.py          # 交互面板
python -X utf8 WorkingTools/tools/terms/terms.py list     # 列五项
```

## 五项

五项入口均位于工作区的 `.workbuddy/tools/terms/`。注入体检须指定书名。只读核验映射时加 `--check`，省略此参数会重新生成映射。

| 项 | 实际命令 | 产出 / 判据 |
|---|---|---|
| 注入体检 | `glossary_inject.py --book <书> --check` | 已定条数、未定条数、块字符与预览；同键异译/重复键/表错误拒绝生成 |
| 术语 × 目映射 | `map_units.py [--book <书>]` | `outputs/terms/<书>.md`、`<书>.json`、`summary.md`、`manifest.json`；`--check` 校验输入摘要与新鲜度 |
| 表格体检 | `lint.py [--book <书>]` | 结构错误 + 语义错误 + 告警；输出「已检查 k 行 / 总 m 行」（状态已定但备注写「不注入」属错误） |
| 候选回流 | `absorb_candidates.py --book <书> --file <md>` | 本目 `record.md` 末尾「## 术语候选」→ 表内「二、待终审」，`--write` 原子写入且幂等 |
| 全量体检 | `health.py` | 结构体检 + 注入生成 + 统计一致 + 视图新鲜度，任一失败退出 1；面板回车默认执行它 |

命令行参数**原样转发**，写什么以 `.workbuddy/tools/terms/` 那份脚本为准（含 `--write`）：

```
python -X utf8 WorkingTools/tools/terms/terms.py check  --book General_Topology
python -X utf8 WorkingTools/tools/terms/terms.py map
python -X utf8 WorkingTools/tools/terms/terms.py lint
python -X utf8 WorkingTools/tools/terms/terms.py absorb --book General_Topology --file Learning/LaTeXNotes/General_Topology/Materials/Cxx/Sxx/Nxx/record.md
python -X utf8 WorkingTools/tools/terms/terms.py health
```

子进程的工作目录固定为工作区根，所以 `--file` 按工作区相对路径写（如 `Learning/LaTeXNotes/<书>/Materials/Cxx/Sxx/Nxx/record.md`）。
判据、表结构、状态模型与已知限制见 `.workbuddy/tools/terms/README.md`。

## 面板里的位置

`launcher.py` 的 `MENU` 是**唯一**的工具清单，菜单项 = 一行元组 + 同名目录，已登记：

```python
("21", "术语（注入块 / 节映射 / 表格体检 / 候选回流）", "terms/terms.py", "面板", "创建与维护"),
```

编号取的是登记时最大的号 + 1（不是按组内顺序）。卡片上的一句话说明在
`panel_core.DESCRIPTIONS` 的 `"21"` 项。

`panel_core.HELP_SLUGS` 与 `resources/help/<slug>.html` 由 `src/make_help.py` 生成，
不在这里手工加；没有帮助页时卡片照样能用。

## 注意

1. 交互面板直接回车 = 全量体检；`list` 列五项。
2. 不加 `--write` 只预演：先看「识别 N 条 / 新增 M / 跳过 K / 拒绝 J」对不对，再写。
3. 改判据先在临时目录伪造表上跑 `python -X utf8 .workbuddy/tools/tests/test_terms.py` 与 `lint.py --file`。
4. 注入固定对照只取「一、已定」且状态 `已定` 的行；`二、待终审`/`三、待裁决` 只列块尾未定清单。候选回流进「二、待终审」（状态 `待终审`），由非写正文会话审核后升 `已定` 并在备注写裁决日期、依据与核验方式。
5. 这些脚本都是纯标准库；打包成 exe 后 `terms.py` 自动转发到 venv 的 python。
