# 模板编译检查

在工作区根目录使用 Python 3 与 XeLaTeX。每次编译创建独立的 `tmp/build/template-suite-*` 目录；检查已有日志时不修改源码或输出文件。

```text
python -X utf8 WorkingTools/tools/template_check/template_check.py --suite
python -X utf8 WorkingTools/tools/template_check/template_check.py --compile Learning/LaTeXTemplate/Exam-Workbook/main.tex
python -X utf8 WorkingTools/tools/template_check/template_check.py tmp/build/my-build
python -X utf8 -B WorkingTools/tools/template_check/test_template_check.py
python -X utf8 WorkingTools/tools/template_check/check_book_links.py tmp/build/my-book
```

- `--suite` 编译主书与空白书、文章与示例、四种题册、四种课件、备课四入口及 `Examples` 下的示例。
- `--compile` 可接受多个普通入口；跨书依赖先用 `Math-Note/build.py` 构建，再传入输出目录。文献库模式需要 Biber，使用文章模板专项测试。
- 传入日志文件或目录时，逐个检查同名 PDF 与最终日志；目录内不要混放其他程序日志。
- 含跨书引用的样例可用 `check_book_links.py` 检查，需要 PyMuPDF；传入实际构建目录，核对习题册的 GoToR 相对路径及主书目标页或命名锚点。没有跨书链接的样例报错。

普通入口在源码目录启动 XeLaTeX 两遍，产物按入口隔离，默认并行两项，可用 `--jobs 1` 串行。检查 TeX 错误、未定义引用或文献、缺失 aux、重复标签、缺字、水平与垂直溢出、日志结束标记与 PDF 文件头；发现问题返回非零，终端列出文件、类别与日志行号。工具不判断版面美观与链接实际跳转。

## 同源样式回归

```text
python -X utf8 -B WorkingTools/tools/template_check/check_notes.py
python -X utf8 WorkingTools/tools/template_check/compare_pages.py before.pdf after.pdf
```

第一条复制各笔记真实导言区与所需组件，在隔离目录编译统一短章，验证目录、定理与引用；第二条需要 PyMuPDF，以 144 dpi 比较每页。两条命令分别检查加载兼容性与版面变化，不能替代每本完整正文的编译。模板 `examples/` 下的短例使用 `--compile` 时，从该模板根目录启动。
