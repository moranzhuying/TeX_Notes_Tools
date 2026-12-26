# check_sensitive.py

检查拟提交文本及本机文本文件中的本机路径和专有词。专有词由同一工具仓的 `tools/sensitive_scan/scan.py` 检查。另检查 Windows 和 Unix 用户目录的通用路径形态。默认读取 `~/.workbuddy/sensitive/words.txt`，也可用 `SENSITIVE_TABLE_DIR` 指定词表目录。

## 用法

```bash
python -X utf8 -B check_sensitive.py
python -X utf8 -B check_sensitive.py --tracked
python -X utf8 -B check_sensitive.py --dir <路径>
```

| 模式 | 检查范围 |
|---|---|
| 默认 | Git 暂存区文本 diff 的新增行，忽略删除行和未暂存编辑 |
| `--tracked` | Git 跟踪且位于当前工作副本的文件，跳过已知二进制后缀 |
| `--dir <路径>` | 指定目录下的文件，跳过已知二进制后缀及 `.git`、`__pycache__`、`.workbuddy`、`node_modules` 内部目录 |

总面板选项 10 以 `--tracked` 运行本脚本。工作副本体检只读符号链接的目标字符串。

退出码 `0` 表示检查通过，`1` 表示命中词表 A 级或通用路径形态，`2` 表示无法完成检查。命中消息只给计数。读取 Git 数据、文本、词表或运行扫描器失败时，修复错误后重试。

## pre-commit 钩子

`pre-commit` 是安装模板。新建笔记工具会在首次提交前安装该钩子。钩子从 Git 仓库根向上查找 `WorkingTools/tools`，兼容旧布局 `Tools/tools` 和 `Tools`。选中的工具根应同时包含 `check_sensitive/check_sensitive.py`、`commit/commit.py` 和 `sensitive_scan/scan.py`。

仓库采用默认 Git 钩子目录时，可以从工作区手动安装：

```bash
cp WorkingTools/tools/check_sensitive/pre-commit <仓库>/.git/hooks/pre-commit
chmod +x <仓库>/.git/hooks/pre-commit
```

钩子使用 `python` 或 Windows 的 `py -3`。仓库、脚本、解释器或扫描器不可用时，Git 提交会中止。工具仓移出仓库祖先的布局后，需要恢复可达的检查入口。修改模板后，已安装的旧钩子仍使用原版本，需逐仓核对更新。

## 注意事项

- 默认模式覆盖本次新增文本，历史提交须单独体检。
- 已知二进制后缀在工作副本体检中跳过。无法按 UTF-8 读取的其他输入会报告检查失败。
