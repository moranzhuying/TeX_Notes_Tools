# LaTeX 笔记工具集

本地 LaTeX 数学笔记的桌面与命令行工具集合：仓库管理、写作流水线、素材核对、术语表与文档体检。各工具的详细用法见对应目录下的说明文档，本文件只做总览与导航。

## 快速开始

```bash
python WorkingTools/src/launcher.py        # 命令行总面板
python WorkingTools/src/panel_qt.py        # 图形总面板（Windows）
WorkingTools\src\run-panel.bat             # Windows 快捷入口；旧名 run_panel.bat 保留转发
```

单独运行某个工具时，可以在工具目录下执行，也可以从工作区根目录用相对路径执行。帮助页与本文件的命令示例统一从工作区根（含 `WorkingTools/` 的那一层，本机为 `D:\LaTeX_Study`）运行，写作 `python -X utf8 WorkingTools/tools/...`；示例里的 `Learning/...`、`School/...` 等相对路径也相对工作区根。进入工具目录直接运行时，参数路径按当前目录解析。

```bash
python -X utf8 WorkingTools/tools/doc_audit/doc_audit.py
python -X utf8 WorkingTools/tools/terms/terms.py health
python -X utf8 WorkingTools/tools/build_single/build_single.py <书目录> --chapter <章目录>
```

## 工具索引

| 目录 | 用途 | 说明 |
|---|---|---|
| `src/` | 面板与打包入口：`launcher.py`、`panel_qt.py`、`panel_core.py` 等 | — |
| `tools/git-setup/` | Git 环境检测、账户与 SSH 配置 | [git-setup.md](tools/git-setup/git-setup.md) |
| `tools/manager/` | 笔记工作区管理：仓库状态、批量提交、本地初始化 | [manager.md](tools/manager/manager.md) |
| `tools/symbols/` | 符号库维护：提取、回填、刷新补全与分发计划（跨书分发配合 preamble_sync） | [symbols.md](tools/symbols/symbols.md) |
| `tools/preamble_sync/` | Math-Note 与十一份笔记样式的校验、预览和同步 | [preamble-sync.md](tools/preamble_sync/preamble-sync.md) |
| `tools/template_check/` | 五模板隔离构建、日志检查与跨书对比 | [README.md](tools/template_check/README.md) |
| `tools/lesson_bundle/` | 同一份数学内容生成笔记、讲义、演示和讲者版 | [README.md](tools/lesson_bundle/README.md) |
| `tools/progress/` | 写作工作台：只读导航、阶段统计、PDF 预览与受控保存 | [progress.md](tools/progress/progress.md) |
| `tools/new_note/` | 从大纲建立书稿、生成笔记文档与资料骨架 | [new-note.md](tools/new_note/new-note.md) |
| `tools/outline_tool/` | 大纲创建、导出与校验 | [outline-tool.md](tools/outline_tool/outline-tool.md) |
| `tools/note_tools/` | 单本笔记入口：提交、习题模式、补导引与小结 | [note-tools.md](tools/note_tools/note-tools.md) |
| `tools/clean-aux/` | 清理 LaTeX 编译产物 | [clean-aux.md](tools/clean-aux/clean-aux.md) |
| `tools/repo-check/` | 仓库体检：规范文件、误跟踪文件与未提交改动 | [repo-check.md](tools/repo-check/repo-check.md) |
| `tools/check_sensitive/` | 提交前本机信息检查与 `pre-commit` 钩子模板 | [check-sensitive.md](tools/check_sensitive/check-sensitive.md) |
| `tools/commit/` | 一键提交：add、commit、push，校验 Conventional Commits | [commit.md](tools/commit/commit.md) |
| `tools/spec_sync/` | 项目规范副本一致性检查与同步（本机专用，不入库） | [spec_sync.md](tools/spec_sync/spec_sync.md) |
| `tools/sync_paths/` | 配置路径检查与修复（本机专用，不入库） | [sync_paths.md](tools/sync_paths/sync_paths.md) |
| `tools/video2text/` | 视频转文字（默认字幕，可选本地转写） | [video2text.md](tools/video2text/video2text.md) |
| `tools/pdf-upright/` | PDF 横躺页转正 | [pdf-upright.md](tools/pdf-upright/pdf-upright.md) |
| `tools/watch-notes/` | 笔记目录监测与历史裁剪 | [watch-notes.md](tools/watch-notes/watch-notes.md) |
| `tools/doc_audit/` | 模板文档、笔记资料、共享样式、链接、日志与检查点体检 | [doc-audit.md](tools/doc_audit/doc-audit.md) |
| `tools/sensitive_scan/` | 提示词守卫与敏感词全库扫描 | [README.md](tools/sensitive_scan/README.md) |
| `tools/doc-hygiene/` | 文档卫生：过时引用、格式与检查点积压 | [doc-hygiene.md](tools/doc-hygiene/doc-hygiene.md) |
| `tools/materials_check/` | 素材核对：图数、目录、页眉页码与干跑对盘 | [materials-check.md](tools/materials_check/materials-check.md) |
| `tools/terms/` | 术语面板入口，调用工作区术语体检与映射工具 | [terms.md](tools/terms/terms.md) |
| `tools/build_single/` | 只读单章隔离编译（非面板项） | [build-single.md](tools/build_single/build-single.md) |
| `tools/tex2docx/` | LaTeX 转 Word 预处理（非面板项） | [preprocess.md](tools/tex2docx/preprocess.md) |
| `tools/show_memory/` | 查看工作记录（已从面板移除） | [show-memory.md](tools/show_memory/show-memory.md) |
| `tools/workspace_view.py` | 工作区总览与本地检索（面板按钮入口） | [workspace.md](tools/workspace.md) |

## 目录结构

```text
WorkingTools/
├── src/                 面板与构建脚本（安装包不带这一层）
├── tools/               各面板工具与独立工具目录，app_paths.py 为共用路径解析
├── resources/           图标、网页面板、帮助页素材
├── CHANGELOG.md         版本与变更概览
└── README.md            本文件
```

打包产物（`LaTeX-Toolbox.exe`、`_internal/`、`_build/`）、本机配置与日志均在 `.gitignore` 中，不入库。

## 开发约定

- 脚本优先使用标准库；`video2text/`、`pdf-upright/` 与部分 PDF 工具按需探测专用解释器。
- 改动工具时同步同名 `.md`、面板菜单 `src/launcher.py` 的 `MENU` 与 `SUBMIT_NO`。
- 提交信息使用 Conventional Commits（`<type>(<scope>): <中文祈使描述>`），由 `commit.py` 校验；变更写入 `CHANGELOG.md`。
- 会修改文件的工具提供 `--dry-run` 或预演模式；面板测试放在 `src/tests/`，工作台测试在 `tools/progress/tests/`，其余工具测试多为对应工具目录下的 `test_*.py`。

## 环境要求

- 建书需要 Python 3.13 或更高版本；部分脚本只用标准库。
- Qt 面板需要 PySide6（可用 PySide6-Essentials 组件）；构建可执行文件需要 PyInstaller。
- 模板逐页比较、讲义 PDF 检查与 PDF 转正需要 PyMuPDF；转 Word 需要 Pandoc 3.x。
- `video2text/` 使用 `yt-dlp`、`faster-whisper`、`av<19` 与 Playwright；详见 [video2text.md](tools/video2text/video2text.md)。
- 工作台浏览器回归需要 Playwright 与 Edge；`tools/progress/tests/test_daily.py` 与 `test_ui_feedback_20261013.py` 调用的 `.cjs` 脚本另需 Node.js 与 jsdom，可用 `NODE_PATH` 指向对应 `node_modules`。
- Windows 下 Git 推送使用 SSH（`github.com` 经 `ssh.github.com:443`）；笔记项目用 XeLaTeX 编译。
- 终端与文件路径需支持 UTF-8；Windows 命令行建议使用 `python -X utf8`。
