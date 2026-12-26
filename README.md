# LaTeX 笔记工具集

维护本地 LaTeX 数学笔记的桌面与命令行工具集合：仓库管理、写作流水线、素材核对、术语表与文档体检。
面板、工具脚本与说明都在本仓库；各工具的详细用法见对应目录下的 `.md`，本文件只做总览与导航。

## 快速开始

```bash
python WorkingTools/src/launcher.py        # 命令行总面板
python WorkingTools/src/panel_qt.py        # 图形总面板（Windows）
WorkingTools\src\run-panel.bat             # Windows 快捷入口，旧名 run_panel.bat 仍可用
```

也可以单独运行某个工具（在工具目录下或从工作区根目录用相对路径）：

```bash
python -X utf8 WorkingTools/tools/doc_audit/doc_audit.py
python -X utf8 WorkingTools/tools/terms/terms.py health
python -X utf8 WorkingTools/tools/build_single/build_single.py <书目录> --chapter <章目录>
```

## 工具索引

| 目录 | 用途 | 说明 |
|---|---|---|
| `src/` | 面板与打包入口：`launcher.py`、`panel_qt.py`、`panel_core.py` 等 | — |
| `tools/git_setup/` | Git 环境检测、账户与 SSH 配置 | `git-setup.md` |
| `tools/manager/` | 笔记工作区管理：仓库状态、批量提交、建仓库 | `manager.md` |
| `tools/symbols/` | 符号库维护：提取 / 回填 / 刷新 cwl / 分发 | `symbols.md` |
| `tools/preamble_sync/` | Math-Note 与十一份笔记样式的递归校验、预览和同步 | [preamble-sync.md](./tools/preamble_sync/preamble-sync.md) |
| `tools/template_check/` | 五模板隔离构建、日志检查、跨书目标与逐页对比 | [复验说明](./tools/template_check/README.md) |
| `tools/lesson_bundle/` | 同一份数学内容生成笔记、讲义、演示和讲者版 | [使用说明](./tools/lesson_bundle/README.md) |
| `tools/progress/` | 写作工作台：只读导航、阶段统计、PDF 预览、受控保存 | `progress.md` |
| `tools/new_note/` | 从大纲建立书稿、生成各书独立文档与资料清单 | [建书说明](./tools/new_note/new-note.md) |
| `tools/outline_tool/` | 大纲创建 / 导出 / 校验 | `outline-tool.md` |
| `tools/note_tools/` | 单本笔记入口：提交 / 习题模式 / 补导引与小结 | `note-tools.md` |
| `tools/clean_aux/` | 清理编译产物（只认 LaTeX 上下文） | `clean-aux.md` |
| `tools/repo_check/` | 仓库体检：规范文件、误跟踪、未提交 | `repo-check.md` |
| `tools/check_sensitive/` | 提交前扫描本机信息，附 `pre-commit` 钩子模板 | `check-sensitive.md` |
| `tools/commit/` | 一键提交：`add → commit → push`，校验 Conventional Commits | `commit.md` |
| `tools/spec_sync/` | 项目规范副本一致性检查与同步（本机专用，不入库） | `spec_sync.md` |
| `tools/sync_paths/` | 配置路径检查与修复（本机专用，不入库） | `sync_paths.md` |
| `tools/video2text/` | 视频转文字（默认字幕，可选本地转写） | `video2text.md` |
| `tools/pdf_upright/` | PDF 横躺页面就地转正 | `pdf-upright.md` |
| `tools/watch_notes/` | 笔记目录监测：定时提交推送与裁剪历史 | `watch-notes.md` |
| `tools/doc_audit/` | 检查模板文档、笔记资料、共享样式、链接、日志及检查点格式 | [文档体检](./tools/doc_audit/doc-audit.md) |
| `tools/sensitive_scan/` | 提示词守卫与敏感词全库扫描 | `README.md` |
| `tools/doc_hygiene/` | 文档卫生：过时引用、风格、检查点积压 | `doc-hygiene.md` |
| `tools/materials_check/` | 素材核对：图数、TOC、页眉页码、干跑对盘、判词新鲜度 | `materials-check.md` |
| `tools/terms/` | 术语面板入口：调用工作区 `.workbuddy/tools/terms/` 的体检、映射、候选回流 | `terms.md` |
| `tools/build_single/` | 只读单章隔离编译（非面板项） | `build-single.md` |
| `tools/tex2docx/` | LaTeX 转 Word 预处理（非面板项） | `preprocess.md` |
| `tools/show_memory/` | 查看工作记录（已从面板移除） | `show-memory.md` |

工具目录中的同名 Markdown 或 README 说明参数、输入输出和验证方法。面板另有图示或 HTML 帮助页。

## 目录结构

```text
WorkingTools/
├── src/                 面板与构建脚本（安装包不带这一层）
├── tools/               一个面板选项对应一个同名目录；app_paths.py 为共用路径解析
├── resources/           图标、网页面板、帮助页素材
├── CHANGELOG.md         版本与变更概览
└── README.md            本文件
```

打包产物（`LaTeX-Toolbox.exe`、`_internal/`、`_build/`）、本机配置与日志均在 `.gitignore` 中，不入库。

## 开发约定

- 脚本以纯标准库为主；`video2text/` 与 `pdf_upright/` 的第三方依赖自动探测专用解释器。
- 新增或改动工具时同步其 `.md`；面板菜单见 `src/launcher.py` 的 `MENU` 与 `SUBMIT_NO`。
- 提交信息遵循 Conventional Commits（`<type>(<scope>): <中文祈使描述>`，`commit.py` 校验）；变更概览写入 `CHANGELOG.md`。
- 只读检查优先：会改文件的工具提供 `--dry-run` 或预演模式；测试放在 `src/tests/`。

## 环境要求

- 建书需要 Python 3.13 或更高版本。核心命令行回归已在 Python 3.13.5 和 3.14.7 下验证。单章清单、审核关联检查等部分功能也通过了 Python 3.12.14 测试。Python 3.10 和 3.11 尚未做实际运行验证。
- Qt 面板需要 PySide6，可使用 PySide6-Essentials 提供的组件。构建可执行文件另需 PyInstaller。模板逐页比较、讲义 PDF 检查与 PDF 扶正需要 PyMuPDF。预处理器导出 Word 时调用 Pandoc。
- `video2text/` 按功能使用 `yt-dlp`、`faster-whisper`、`av<19` 和 Playwright。
- 工作台浏览器回归需要 Playwright 与 Edge。`tools/progress/tests/test_daily.py` 另需 Node.js 和 jsdom，隔离安装时可用 `NODE_PATH` 指向对应的 `node_modules`。
- Windows 下推送走 SSH（`github.com` 经 `ssh.github.com:443`）；工作台的 TeXStudio 探测面向 Windows。
- 笔记项目使用 XeLaTeX 编译；构建中文字体与宏包由工作区 TeX Live 提供。
- 终端与文件路径需支持 UTF-8；Windows 命令行建议 `python -X utf8`。
