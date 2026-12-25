# Windows 图形面板打包

在工具仓库根目录，用安装了 PySide6 和 PyInstaller 的 Python 运行。

```text
python -X utf8 src/build_exe.py --onedir
python -X utf8 src/build_exe.py --onefile
```

目录模式是默认值。两种模式都需要把与 EXE 同级的 `tools/` 一同分发。目录模式还需要 `_internal/`。构建仅复制已跟踪的公开运行文件及打包脚本明确列出的公开候选模块。

每次构建在 `tmp/build/workingtools/` 下创建独立目录。`--build-root` 可指定另一构建根。命令只处理本次构建目录并保留旧产物，构建失败时检查输出目录中的 `selftest.log` 和 PyInstaller 日志。自检会加载 Qt、验证帮助与图标，并用公开的只读探针核对 Unicode 参数与输出。`tools/sync_paths/` 和 `tools/spec_sync/` 属于本机扩展，未安装时面板会标明未配置。

在笔记工作区里便携使用时，将整份包放在工作区之下，与 `Learning/` 同级。安装到别处时，在 `%APPDATA%\LaTeX-Toolbox\config.json` 中配置 `workspace`。可选的媒体和工作区工具可能需要另配解释器或本地脚本。
