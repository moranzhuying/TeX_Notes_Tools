# WorkingTools · 更新日志

本文件记录对本项目有意义的变更。格式参照 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，提交信息遵循 [Conventional Commits](https://www.conventionalcommits.org/zh-hans/v1.0.0/)。

## [2027-01-02]

### 修复

- 消除 bandit 阻断项


## [2026-12-30]

### 新增

- 工作台变更扫描改用 `os.scandir` 快速元数据遍历，保留原有符号链接、重解析点与错误语义
- 工作台 `/navigation`、`/data` 接入按册快照缓存：`IndexStore` 按元数据指纹复用导航与完整扫描结果，写成功后按册失效，只读会话不写磁盘缓存，可用构造参数或 `LATEX_WORKBENCH_INDEX=0` 关闭
- `/aggregate`、`/report`、`/search` 接入按册缓存，搜索缓存已登记 TeX 的原文、小写文本与 `sha256` 摘要

### 修复

- 恢复命名整改遗漏的跨模块公开函数名：`materials_check.default_ebook` 与 `preamble_sync` 的 `safe_path`、`inventory`、`hashes`，修复 `/unit-context`、`/original-pdf` 与 `workspace_view` 导言区比较
- 修正 `test_no_old_panel.py` 的旧函数名引用，并在两处测试模块复制清单补 `workbench_index`

## [2026-12-29]

### 新增

- `doc_audit` 新增编码检查（UTF-8 无 BOM、LF，`.bat` ASCII+CRLF）与命名检查（两级 `.workbuddy` 的 REF、检查点、工具脚本与用户级 refs）；编码检查覆盖 `src` 的 `.bat`/`.cmd`（`.cmd` ASCII+LF），命名检查覆盖既有范围
- README 工具索引补 `workspace_view.py`（工作区总览），补充工作台第二个需 Node/jsdom 的回归测试说明
- 新增报告体例与常用命令检查

### 变更

- 按代码规范整改工具代码与说明，工具代码、QSS、图标与文档直引号统一风格
- `sync_paths` 检查与修复 `progress/workbench_local.json` 的 `root`（替代已退役的 `progress.conf`）
- 面板第 13 项视频转文字默认只取字幕、无字幕需显式转写；`keep_audio` 默认保留并正确映射 `--keep-audio` / `--drop-audio`；第 11、19、20 项卡片与帮助页按实际只读/默认行为收窄说明
- 帮助页与工具说明同步实际参数、示例路径与默认值（大纲导出位置、`--write-levels`、`commit.py --log` 顺序、敏感词词表与打码说明、设置页自检说明、符号库跨书分发走 `preamble_sync` 等）

### 修复

- `git-setup` 文档与实际 SSH 配置逻辑（已有 `Host github.com` 段就地补齐/修正）一致
- `repo-check` 文档补全误跟踪编译产物后缀；修正 `commit.py`、`note_tools.py`、`video2text` 配置示例与测试说明中的旧路径

## [2026-12-28]

### 变更

- 六个面板工具目录改为 kebab-case：`clean-aux`、`doc-hygiene`、`git-setup`、`pdf-upright`、`repo-check`、`watch-notes`，旧目录保留兼容转发入口

## [2026-12-24]

### 新增

- 新增 record 词表、检查点格式与 README 节序检查

## [2026-12-19]

### 变更

- 统一 CHANGELOG 体例并更新提交脚本
- 重整 README 并同步工作区脚本路径

### 修复

- 允许在历史归档上新建日期小节
- 适配规范重排与用户级禁用清单
- 适配用户级记忆新节名

## [2026-12-08]

### 新增

- 新增素材核对（面板第 20 项）与文档卫生（面板第 19 项）工具

### 变更

- `new_note` 按新结构生成 Materials 骨架与大纲，同步 README 与 CHANGELOG

### 修复

- 修正 `doc_audit` 台账计数并清理 CHANGELOG 表情符号

## [2026-11-27]

### 新增

- 新增文档体检（面板第 17 项）与敏感词扫描（面板第 18 项）

### 变更

- 面板改进单实例、切页保活、列宽自适应与帮助入口，`commit.py` 按层级查找 CHANGELOG

### 修复

- 修正 `launcher` 脚本解析路径与启动交互问题

## [2026-11-12]

### 新增

- 新增 `watch_notes` 目录监测与 `panel_qt` 图形总面板；新增图文帮助文档与界面字号高 DPI 适配

### 变更

- 应用化改造为程序、数据、工作区三分（源码收进 `src/`、工具移入 `tools/`、资源独立并改 onedir 打包），调整面板卡片、主题与帮助入口

### 修复

- 完成多轮全工具缺陷清理与回归，修复清理、提交、符号库与 `watch_notes` 历史裁剪问题

## [2026-11-07]

### 变更

- 为 `video2text` 文档补充调用方快速路径说明

## [2026-10-28]

### 新增

- 纳入 `tex2docx/preprocess.py` 预处理工具
- `video2text` 支持反相片源

### 变更

- 改进符号库引用统计与删除安全，补全工具文档并整理说明

### 修复

- 修复 `video2text` 锁判定、`repo_check` 区域前缀与符号库清理问题

## [2026-10-22]

### 新增

- 新增 PDF 转正工具（面板选项 15），支持递归扫描

### 变更

- 转正输出改为就地覆盖并备份原件，补充使用说明与工具表

## [2026-10-15]

### 新增

- `new_note` 与 `note_tools` 支持生成与补齐导引、小结

### 变更

- 移除旧版写作追踪表与退役入口，保留新版工作台

## [2026-10-14]

### 新增

- 工作台 PDF 预览支持在独立标签页打开

## [2026-10-13]

### 变更

- 工作台建立按书独立的保存许可模型，明确发布边界并保持旧入口退役
