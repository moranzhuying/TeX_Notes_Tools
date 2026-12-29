# 数学笔记样式同步

`preamble_sync.py` 比较 Math-Note 与十一份数学笔记的 `preamble/`，按相对路径递归计算文件摘要。同步方向只有 Math-Note 到十一份笔记。默认执行只读校验；`--root` 可指定按同样结构准备的隔离工作区。

## 样式更新流程

以下命令从工作区根目录运行。显式 `--root` 优先，其次使用面板配置的 `workspace`，未配置时使用程序目录的父目录。更新模板前登记新基线，基线文件的父目录须已存在。

```powershell
python -X utf8 -B WorkingTools/tools/preamble_sync/preamble_sync.py
python -X utf8 -B WorkingTools/tools/preamble_sync/preamble_sync.py baseline --manifest tmp/build/preamble-baseline-next.json
```

基线只写一次。已有旧 Math-Note 样式的隔离副本时，可给 `baseline` 加 `--from-directory <旧 preamble 目录>`，工具会核对该副本仍与十一份笔记一致。

在 Math-Note 中修改 `preamble/` 并用 XeLaTeX 验证后预览：

```powershell
python -X utf8 -B WorkingTools/tools/preamble_sync/preamble_sync.py plan --manifest tmp/build/preamble-baseline-next.json
```

预览列出每个新增或替换路径，并打印与基线、源文件和目标状态对应的 SHA256；将该值作为 `--expect` 参数应用：

```powershell
python -X utf8 -B WorkingTools/tools/preamble_sync/preamble_sync.py apply --manifest tmp/build/preamble-baseline-next.json --expect <计划SHA256>
python -X utf8 -B WorkingTools/tools/preamble_sync/preamble_sync.py check
python -X utf8 -B WorkingTools/tools/doc_audit/doc_audit.py
```

工具只处理固定十一份笔记的 `preamble/`。目标内容未获确认、本地存在额外文件、源文件删除或改名都会使整批计划停止；模板与目标之间允许递归新增文件。有意删除或搬移旧文件时，按工作区数据保护规则单独处理。

## 备份与中断恢复

执行时先在 `.workbuddy/backup/preamble-sync/transaction-*` 完成被替换文件的逐字节备份，再执行替换。`plan.json` 列出授权的全部变更；`before/` 保留原工作区相对路径，`applied.jsonl` 逐条记录已写入并通过核验的文件。全部十二份样式核对通过后生成 `complete`。

写入故障可能使部分文件已更新。若 Math-Note 源未再修改，使用同一份基线重新预览，已与当前模板一致的文件会被跳过。需要还原时，先对照 `plan.json` 中的前后摘要与当前文件；被覆盖文件的原件在 `before/`，新增文件在计划中的旧摘要为 `null`。

符号工具继续从 `preamble/macros.tex` 提取与分发，章节隔离编译继续复用主入口导言区，布局组件目录的拆分无需改变这些入口。调整 Math-Note 符号后，按原流程刷新 TeXStudio 补全。

## 隔离测试

```powershell
python -X utf8 -B -m unittest discover -s WorkingTools/tools/preamble_sync -v
python -X utf8 -B WorkingTools/tools/doc_audit/doc_audit.py --self-test
```
