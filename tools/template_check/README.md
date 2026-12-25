# 模板编译检查

在工作区根目录使用 Python 3 和 XeLaTeX。每次编译创建独立的 tmp/build/template-suite-* 目录。检查已有日志时不会修改源码或输出文件。

```text
python -X utf8 WorkingTools/tools/template_check/template_check.py --suite
python -X utf8 WorkingTools/tools/template_check/template_check.py --compile Learning/LaTeXTemplate/Exam-Workbook/main.tex
python -X utf8 WorkingTools/tools/template_check/template_check.py tmp/build/my-build
python -X utf8 -B WorkingTools/tools/template_check/test_template_check.py
python -X utf8 WorkingTools/tools/template_check/check_book_links.py tmp/build/my-book
```

--suite 编译主书和空白书、文章和示例、四种题册、四种课件、备课四入口及 Examples 下的示例。--compile 可传多个普通入口。跨书依赖请先用 Math-Note/build.py 构建，再传入输出目录。文献库模式需要 Biber，请使用文章模板的专项测试。只传日志文件或目录时，逐个检查同名 PDF 与最终日志，目录内不要混放其他程序的日志。

含跨书引用的样例可另用 check_book_links.py 检查，需 PyMuPDF。传入实际构建目录，逐条核对习题册的 GoToR 相对路径和主书中的目标页或命名锚点。没有跨书链接的样例会报错。

每个普通入口在其源码目录启动 XeLaTeX 两遍，产物按入口隔离，默认同时运行两项，可用 --jobs 1 串行。检查 TeX 错误、未定义引用或文献、缺失 aux、重复标签、缺字、水平与垂直溢出、日志结束标记及 PDF 文件头。发现任一问题时返回非零，终端列出文件、类别、日志行号。工具不检查版面美观和链接的实际跳转。

### 同源样式回归

```text
python -X utf8 -B WorkingTools/tools/template_check/check_notes.py
python -X utf8 WorkingTools/tools/template_check/compare_pages.py before.pdf after.pdf
```

第一条复制各本笔记的真实导言区和所需组件，在隔离目录编译统一短章，验证目录、定理与引用。第二条需要 PyMuPDF，以 144 dpi 比较每一页。两条命令分别检测加载兼容性和版面变化，不能代替每本完整正文的编译。模板 examples/ 下的短例用 --compile 时从该模板根目录启动。
