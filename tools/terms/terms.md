# 术语（terms）

术语层的面板入口。解析与判据位于 `.workbuddy/tools/terms/`，`terms_core.py` 为唯一解析器，`health.py` 为统一体检；本目录只提供入口，不复制判定逻辑。

```text
python -X utf8 WorkingTools/tools/terms/terms.py          # 交互面板
python -X utf8 WorkingTools/tools/terms/terms.py list     # 列出五项
```

## 五项

五项入口均位于工作区 `.workbuddy/tools/terms/`。注入体检须指定书名；只读核验映射时加 `--check`，省略该参数会重新生成映射。

| 项 | 实际命令 | 产出与判据 |
|---|---|---|
| 注入体检 | `glossary_inject.py --book <书> --check` | 已定条数、未定条数、块字符与预览；同键异译、重复键、表错误拒绝生成 |
| 术语与目映射 | `map_units.py [--book <书>]` | `outputs/terms/<书>.md`、`<书>.json`、`summary.md`、`manifest.json`；`--check` 校验输入摘要与新鲜度 |
| 表格体检 | `lint.py [--book <书>]` | 结构错误、语义错误与告警；状态已定但备注写「不注入」属错误 |
| 候选回流 | `absorb_candidates.py --book <书> --file <md>` | 本目 `record.md` 末尾「## 术语候选」写入表内「二、待终审」，`--write` 原子写入且幂等 |
| 全量体检 | `health.py` | 结构体检、注入生成、统计一致与视图新鲜度，任一失败退出 1；面板回车默认执行 |

命令行参数原样转发给对应脚本，写盘行为以 `.workbuddy/tools/terms/` 中的脚本为准：

```text
python -X utf8 WorkingTools/tools/terms/terms.py check --book General_Topology
python -X utf8 WorkingTools/tools/terms/terms.py map
python -X utf8 WorkingTools/tools/terms/terms.py lint
python -X utf8 WorkingTools/tools/terms/terms.py absorb --book General_Topology --file Learning/LaTeXNotes/General_Topology/Materials/Cxx/Sxx/Nxx/record.md
python -X utf8 WorkingTools/tools/terms/terms.py health
```

子进程工作目录固定为工作区根，`--file` 按工作区相对路径填写。判据、表结构、状态模型与已知限制见 `.workbuddy/tools/terms/README.md`。

## 注意

1. 交互面板直接回车执行全量体检；`list` 只列五项。
2. 不加 `--write` 只预演，先核对「识别 N 条／新增 M／跳过 K／拒绝 J」再写。
3. 改判据前先在临时目录伪造表上运行 `python -X utf8 .workbuddy/tools/tests/test_terms.py` 与 `lint.py --file`。
4. 注入固定对照只取「一、已定」且状态为 `已定` 的行；「二、待终审」「三、待裁决」只在块尾列为未定清单。候选回流进入「二、待终审」（状态 `待终审`），经非写正文会话审核后升为 `已定`，并在备注写裁决日期、依据与核验方式。
5. 脚本均为纯标准库；打包成 exe 后 `terms.py` 自动转发到环境中的 Python。
