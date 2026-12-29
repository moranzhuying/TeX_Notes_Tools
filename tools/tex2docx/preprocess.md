# LaTeX 转 Word 预处理

将 LaTeX 论文转换为学校要求的 `.docx`。Pandoc 直接转换时容易在定理环境、交叉引用与自定义宏等处出错，本脚本先把源文件改写为 Pandoc 可处理的形式。

## 用法

先用 `python preprocess.py main.tex --preview` 查看展开文本与跳过的输入；此模式不写文件，也不调用 Pandoc。存在缺项时退出码为 1，预览文本可能不完整。

```bash
# 只生成中间 tex 供人工检查
python preprocess.py main.tex -o main_flat.tex

# 调用 Pandoc 生成 docx
python preprocess.py main.tex --pandoc out.docx

# 套用学校 Word 模板样式
python preprocess.py main.tex --pandoc out.docx --reference-doc 学校模板.docx

# 显式指定定义文件；默认读取同目录 preamble/*.tex，找不到时回退 structure.sty
python preprocess.py main.tex --sty preamble/macros.tex -o main_flat.tex
```

转 docx 时若报图片缺失，可加 `--resource-path`：

```bash
pandoc main_flat.tex -o out.docx --resource-path="论文目录"
```

## 处理内容

1. 递归展开 `\input` 与 `\include`，路径以主文件目录为基准，与 LaTeX 编译一致。
2. 解析导言文件：读取 `preamble/*.tex`（旧布局为 `structure.sty`）中的 `\newcommand` 无参宏，反复替换直到收敛。
3. 定理环境按节编号：读取 `\newtcbtheorem` 获取环境名与中文名，输出如 `**定理 1.1（谱定理）**`，同时建立标签到编号的映射。
4. 交叉引用静态化：把 `\cref`、`\Cref`、`\autoref` 转为 `\ref`，再将可查到的 `\ref` 替换为编号；无法查到的留给 Pandoc。
5. 清理 Pandoc 不识别的命令，如 `\medskip`、`\hfill`、`\vspace`、`\addcontentsline` 与 `multicols`。

## 已知限制

- 编号为静态文本，Word 中增删定理后需重新运行；这样不会产生乱码标签。
- 带参数的宏不展开，脚本只在报告中列出，需人工处理。
- 图、表的交叉引用交给 Pandoc，只在 `\label` 位于 figure 或 table 时生成编号。
- 并排 `minipage` 图会变为表格，第一个 caption 可能丢失，需手工补。
- 部分模板开头会保留 `Contents`、`starttoctoc` 等残留字样，转换后需通读并手工删除；这类结构问题无法穷尽覆盖。

## 依赖与约束

需要 Python 标准库与 Pandoc 3.x，不需要 LaTeX 环境。输入展开遇到缺失文件、无法解析的宏路径、循环或超过递归深度时中止导出。中间文件与 Word 输出必须互不相同，也不能覆盖主文件、已展开子文件、读取的样式或参考模板。
