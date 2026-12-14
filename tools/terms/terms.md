# 术语（terms）

术语层的面板入口。四件工具都在 `.workbuddy/tools/terms/`（注入那件在
`.workbuddy/tools/glossary_inject.py`），本目录只放**入口**，判定逻辑一行都不复制：
改判据只改 `.workbuddy` 那份，这里跟着用。

```
python -X utf8 Tools/tools/terms/terms.py          # 交互面板
python -X utf8 Tools/tools/terms/terms.py list     # 只列四项
```

## 四项

| 项 | 实际命令 | 产出 / 判据 |
|---|---|---|
| 注入体检 | `glossary_inject.py --book <书> --check` | 注入块条数与字符数（GT 现测 151 条 / 12052 字符） |
| 术语 × 目映射 | `map_units.py [--book <书>]` | `outputs/terms/<书>.md`、`<书>.json`；`summary.md` 十本总表**只在不带 `--book` 全量跑时**更新，`--book` 不动它 |
| 表格体检 | `lint.py [--book <书>]` | 九项判据，只查表本身；现测十本 0 处 |
| 候选回流 | `absorb_candidates.py --book <书> --file <md>` | 「## 术语候选」→ 表内「二、待终审」，状态 `待终审`，不进注入 |

命令行参数**原样转发**，写什么以 `.workbuddy` 那份脚本为准（含 `--write`）：

```
python -X utf8 Tools/tools/terms/terms.py check  --book General_Topology
python -X utf8 Tools/tools/terms/terms.py map
python -X utf8 Tools/tools/terms/terms.py lint
python -X utf8 Tools/tools/terms/terms.py absorb --book General_Topology --file tmp/out.md
```

子进程的工作目录固定为工作区根，所以 `--file` 按工作区相对路径写（`tmp/out.md`）。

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

1. 不加 `--write` 只预演：先看「识别 N 条 / 新增 M / 跳过 K」对不对，再写。
2. `lint.py` 有 `--file <表>` 自测口，改判据先在伪造表上验一遍。
3. 注入块只取「已定」行；候选回流进的是「待终审」，人工核过才改状态。
4. 这四项都是纯标准库脚本，面板里用哪个解释器都跑得起来；打包成 exe 后
   `terms.py` 会自动转发到 venv 的 python（脚本本身用不到第三方包）。
