# check_sensitive.py

检查拟提交文本及本机文本文件中的本机路径与专有词。专有词扫描由同仓库的 `tools/sensitive_scan/scan.py` 负责；本脚本同时检查 Windows 与 Unix 用户目录路径形态。词表默认从 `~/.workbuddy/sensitive/words.txt` 读取，可用 `SENSITIVE_TABLE_DIR` 指定目录。

## 用法

```bash
python -X utf8 -B check_sensitive.py
python -X utf8 -B check_sensitive.py --tracked
python -X utf8 -B check_sensitive.py --dir <路径>
```

| 模式 | 检查范围 |
|---|---|
| 默认 | Git 暂存区文本差异的新增行，忽略删除行与未暂存编辑 |
| `--tracked` | Git 跟踪且位于当前工作副本的文件，跳过已知二进制后缀 |
| `--dir <路径>` | 指定目录下文件，跳过二进制后缀及 `.git`、`__pycache__`、`.workbuddy`、`node_modules` 内部目录 |

总面板选项 10 以 `--tracked` 运行本脚本。工作副本体检只读取符号链接的目标字符串，不跟随进入。

## 退出码

`0` 表示通过；`1` 表示命中词表 A 级词或通用路径形态；`2` 表示检查无法完成。命中消息只报告计数。Git、文本、词表或扫描器读取失败时修正原因后重试。

## pre-commit 钩子

`pre-commit` 是安装模板。新建笔记工具在首次提交前安装该钩子；钩子从 Git 仓库根向上查找 `WorkingTools/tools`，兼容旧布局 `Tools/tools` 与 `Tools`。选中的工具根须同时包含 `check_sensitive/check_sensitive.py`、`commit/commit.py` 与 `sensitive_scan/scan.py`。

使用默认 Git 钩子目录时，可从工作区手动安装：

```bash
cp WorkingTools/tools/check_sensitive/pre-commit <仓库>/.git/hooks/pre-commit
chmod +x <仓库>/.git/hooks/pre-commit
```

钩子使用 `python` 或 Windows 的 `py -3`。仓库、脚本、解释器或扫描器不可用时，提交中止。工具仓移出仓库祖先范围后需恢复可检查的入口；模板更新后，已安装的旧钩子仍使用旧版本，需逐仓核对更新。

## 注意

- 默认模式只覆盖本次新增文本；历史提交需单独体检。
- 工作副本体检跳过已知二进制后缀；无法按 UTF-8 读取的输入报告检查失败。
