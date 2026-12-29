# 写作工作台 · 使用说明

日常入口为 `workbench_launcher.py`，设计边界见 [progress-design.md](progress-design.md)。默认只读；保存与打开编辑器须分别授权。

## 启动

从工作区运行 `python -X utf8 WorkingTools/src/launcher.py`，选择写作工作台。选项 4「写作工作台（默认只读）」打开前台配置面板 `progress/workbench_launcher.py`，检查 root、端口与 TeXstudio 路径后启动由面板托管的服务。默认端口 `7656`，默认不授权保存、初始化或打开编辑器；`allow-open` 需单独开启。端口被占用时报告错误，不结束占用进程；可另选端口。

独立启动且不打开浏览器：

```text
python -X utf8 WorkingTools/tools/progress/workbench_server.py --root Learning/LaTeXNotes --port 7656 --no-browser
```

独立 CLI 与日常面板默认端口均为 `7656`。独立 CLI 用 `Ctrl+C` 退出；日常面板在停止或返回前提醒保存网页输入，退出后只停止自己托管的服务。工作台不读取旧版脚本、配置或标记数据；启动面板与编辑页不提供旧标记迁移或认领按钮。

## 逐书保存与打开权限

面板选项 7 独立启用或撤销保存权限，`allow-open` 不会授予保存权限。启用时输入已核实的书名到永久 `book_id` 的 JSON 对象，再输入 `SAVE` 确认许可根；配置包含 `allow_write`、`write_books`、绝对路径 `write_root` 与 `write_book_ids`。每本书使用独立 UUID，重复 ID 或别名不能继承许可；配置不完整时保持只读，完整配置失配时拒绝启动，root 变化清空全部许可。启动及每次 POST 都重新核验根目录、书目录边界与永久身份。面板不自动初始化书籍，不生成审核结论，不修改 TeX。

配置写入使用临时文件、fsync 与原子替换；配置与临时文件均在 `.gitignore` 中，损坏的配置不自动覆盖。修改配置前停止服务，配置在下次显式启动时生效；逐书许可属于本地配置，不随代码分发。

## 日常使用

### 继续写作与外部修改提示

浏览器按服务地址和书架根路径记住上次选中的书、单元、总结范围与视图；下次打开时重新核对登记，有效选择才恢复。页面顶部显示基线读取时间、文件变化提示与「重新读取磁盘（保留输入）」按钮；页面重新获得焦点、变为可见及可见期间每 10 秒检查 `/changes?since=<书名版本JSON>`，隐藏时停止定时检查。

变化提示只比较相关文件的路径、修改时间与大小，属于统计签名，不是内容哈希或完整审计；相同元数据下的内容替换可能漏报。外部变化只把已有快照标记为过期，不覆盖未保存输入、不改写审核结论、不自动编译。手动重新读取允许使用 `force=1` 绕过 TTL；扫描失败保留最后有效基线并显示错误。原书、单位或总结范围被移除时保留导航和草稿并禁止保存，只有明确放弃旧草稿并重新选择后才恢复编辑。

### 当前写作单元与交接

「当前写作单元」从登记正文和审核表读取注释 TODO、审核阶段、版本说明、疑点及证明稿是否存在。当前正文可复用 TeXstudio 授权与确认操作；交接操作按点击时重新读取并复制草稿，无剪贴板许可时选中文字供手动复制。问题汇总可筛选当前单元、所属总结、当前章或全部已载入结果，筛选只影响清单，不改变书级统计范围。

### 源码提示与打开编辑器

- `/participation?book=&unit=` 递归检查 `main.tex` 中的基础 `input`、`include`、`includeonly`，返回静态链可见性、待核实原因、源码与 PDF 时间；条件、宏目标、缺失或歧义目标、循环与复杂控制标为待核实，不据此断言分支激活。
- 「打开当前审核单位」与「打开当前搜索命中」分别确认。命中按钮提交完整路径、行号，POST `/open` 要求 `book`、`unit`、`confirm=true`、匹配的 `path` 与有效行号，并同时需要独立 `--allow-open` 与 CSRF。TeXstudio `--line` 作为分离参数提交；响应只表示请求已提交，不保证编辑器完成定位。
- GET `/session` 只读返回服务标识、随机会话 ID、root、端口及启动授权，不返回 CSRF，不改变权限。

## 五项按需功能

`workbench_features.py` 提供登记 TeX 同文件全文搜索、行号只读上下文、review 疑点／阶段待补修订／TODO 聚合，以及统计和报告共用汇总。未检查不计欠账，结论与疑点分离；运行时主动计划和当前位置单列；旧私有备注与原文不导出。未初始化书仍读取 review 权威，缺少依据不计版本核验完成，stale 单列；四阶段分母为全书登记目、直接节与附录单位；总结只统计已有 summaries，章与节分表，不合成总完成率。

接口：

- GET `/search?q=&book=&limit=`（`book` 为空时查当前书架，`limit` 为 1–300）、`/source?book=&unit=&line=`、`/aggregate?book=`、`/stats?book=`、`/issues?book=`、`/report?book=`（Markdown 附件）。
- 慢全量操作只由按钮显式请求，无跨请求陈旧缓存。审核按钮只提交相对最新基线发生变化的字段；保存或恢复后审计与汇总失效，409 保留输入但清空旧汇总。

工作台按需读取登记书根 `main.pdf`：GET `/pdf?book=` 流式读取并支持单 Range（206／416），`/pdfinfo?book=` 与 `/pdfpage?book=&q=` 提供页码信息；文本层定位使用固定参数、30 秒超时的 `pdftotext`，最长连续命中段优先，空词拒绝，没有 PDF 或工具时明确降级，不执行 OCR 或自动编译。页面 CSP 仅增加 `frame-src self`，允许同源受控 PDF，不允许外部地址。

打开编辑器还需独立授权。可另开只读服务示例（端口须空闲）：

```text
python -X utf8 WorkingTools/tools/progress/workbench_server.py --root <书架目录> --port 7657 --no-browser --allow-open --texstudio <TeXstudio可执行文件路径>
```

该服务仍为只读，仅授权调起编辑器；用户在 TeXstudio 中自行编辑不受工作台限制。总面板选项 4 的默认权限不变。

## 只读原型与受控保存

`workbench_readonly.py` 与 `workbench-readonly.html` 是独立验证入口：读取目录绑定、record、review 与源码 TODO，生成离线快照；默认未检查，不把源码有内容或旧 `done` 标记当审核通过。支持节级直接正文、标准目与附录，绑定冲突和旧记录候选只列出，不迁移、不重编号、不修改 TeX 或 Markdown；快照不保存状态。

`workbench_store.py` 仅使用标准库，提供 `init(root, book_dir)` 与 `BookStore(root, book_dir)`。打开对象只读；显式初始化后才有每书 `Materials/workbench/book.json` UUID 与 `runtime.json`，身份存在后不重写。不要对真实书籍批量初始化。

- `read_review(unit_id)` / `patch_review(unit_id, patch, expected, expected_basis)`：按登记、record 与唯一 review 行核验，只补丁 `body`、`source`、`math`、`proof`、`issues`、`conclusion`。`expected` 取读取返回的 `sha256`，`expected_basis` 取同次返回的 `basis_token`。
- `read_runtime()` / `patch_runtime(patch, expected, expected_revision)`：更新当前位置、计划与版本依据的强类型字段，不接受整文件覆盖。
- `create_summaries()` 显式建立章、节、附录范围表；`read_summary(scope)` / `patch_summary(scope, patch, expected, expected_basis)` 只接受 `summary` 与 `reason`，摘要标识覆盖该范围登记的正文、台账与来源。
- `list_backups()` / `restore(backup_id, expected)`：只恢复本书备份清单中存在的 runtime、summary 或登记审核文件，禁止任意路径，禁止恢复身份文件。

审核状态与原始 TeX、登记、record、`Source.md` 的 SHA256 依据写入同一 Markdown 文件的 HTML 注释；正文变化只显示 stale，不改结论；缺少依据显示 missing。修改结论或疑点但不重新声明阶段会使原依据 missing，不视为复核完成。数学通过需要明确通过结论且没有未决疑点。文件版本一致、审核表声明与独立数学复核分别显示。

保存使用持久文件 OS advisory 书锁、完整 SHA256 条件检查、不退让备份、同盘临时文件 fsync、原子替换与读后核对；失败时临时文件留证，不删除；旧 mkdir 锁目录不动。读后核对失败可能已更改目标，应重新读取并选择备份恢复。陈旧或他人锁不自动删除；本地有写权限且不遵守书锁的编辑器不在协作锁保证范围内。

```text
python -X utf8 WorkingTools/tools/progress/workbench_store.py --help
python -X utf8 WorkingTools/tools/progress/workbench_store.py --root <隔离root> --book <书目录> init
python -X utf8 WorkingTools/tools/progress/workbench_store.py --root <隔离root> --book <书目录> review C05/S02
python -X utf8 WorkingTools/tools/progress/workbench_store.py --root <隔离root> --book <书目录> patch-review C05/S02 --patch '{"body":"进行中"}' --expected <sha256> --expected-basis <basis_token>
```

## 独立 HTTP / UI

`workbench_server.py` 与 `workbench-editor.html` 提供 HTTP 服务与保存逻辑。默认只读；同时指定 `--allow-write` 与重复的 `--write-book <已登记目录名>` 才授权该书，网页初始化仍需确认。读取未初始化书不会自动初始化。

```text
python -X utf8 WorkingTools/tools/progress/workbench_server.py --root <隔离root> --port 7655 --no-browser
python -X utf8 WorkingTools/tools/progress/workbench_server.py --root <隔离root> --port 7655 --no-browser --allow-write --write-book Book
```

服务仅绑定 `127.0.0.1`，关闭服务由 CLI 控制。GET 接口包括 `/data`、`/unit-tasks?book=&unit=`、`/review?book=&unit=`、`/runtime?book=`、`/summary?book=&scope=`、`/backups?book=`；POST 接口包括 `/init`、`/patch-review`、`/patch-runtime`、`/create-summaries`、`/patch-summary`、`/restore`，接收精确 JSON 字段。初始、创建与恢复需 `confirm=true`；补丁与恢复需完整 `expected`，runtime 还需 `revision`，审核与总结还需同次读取的 `basis_token` 作为 `expected_basis`。状态码：400 输入错误、403 未授权、409 冲突、500 持久化或读取失败。

服务校验 Host 与 Origin，POST 要求同源 Origin 与进程随机 CSRF header，只接受定长 `application/json`（最多 65536 字节）；不启用 CORS，响应 `no-store`，只允许访问根页面；GET 不创建锁或目录。页面显示 missing 与 stale；冲突时刷新基线但保留输入，需明确重试；失败或无响应不显示成功。锁沿用保存层的持久句柄，不删除。

回归测试位于 `tests/`，使用隔离资料副本并启动、结束自己创建的临时服务；真实书架只读核对，不在其中试写。隔离演示可用已初始化的 fixture：

```text
python -X utf8 WorkingTools/tools/progress/workbench_server.py --root <隔离fixture书架目录> --port 7655 --no-browser --allow-write --write-book Book
```

在浏览器打开控制台打印的回环地址，结束时按 `Ctrl+C`。只读演示把 root 指向自建的只读样例书架目录，并去掉 `--allow-write` 与 `--write-book`。不要直接双击 `workbench-editor.html`，该页面依赖在线服务。

## PDF 预览

独立编辑页可查看登记书的 `main.pdf`。选择「浏览当前书 PDF」或搜索命中的「查看 PDF」后，在固定预览窗口输入页码并点击「跳页」；点击关闭按钮或在预览工具栏按 `Esc` 返回原页面位置与焦点。读取未完成时，预览收起并在搜索面板 PDF 页签保留提示。遇到灰屏时，可在快照加载完成后点击「独立标签页打开 PDF」，新标签会打开输入页码；浏览器可能要求允许本次弹窗。真实浏览器验收测试使用独立 Edge 窗口核对阅读器页码与截图色块，并记录独立标签、直接 HTTP 与窄窗口控件检查结果。
