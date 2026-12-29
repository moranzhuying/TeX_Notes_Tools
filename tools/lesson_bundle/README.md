# 从一份数学内容生成四种讲课材料

从工作区根目录运行。无参数时使用 [不动点示例](example/lesson.tex)，并用 PyMuPDF 验证四份成品中的公共例题、阅读补充与讲者备注。

```text
python -X utf8 -B WorkingTools/tools/lesson_bundle/lesson_bundle.py
python -X utf8 -B WorkingTools/tools/lesson_bundle/lesson_bundle.py "自己的课程目录"
```

把 example 复制到自己的课程目录，保留 `title.tex` 与 `lesson.tex`，标题、作者与内容只改这一份。每次构建在 `tmp/build` 下创建独立目录，四个入口共同读取 `shared` 中的同一份快照，终端最后列出 PDF 路径。课堂分发只取所需的公开 PDF，不使用包含讲者备注的源码或 `presenter.pdf`。

| 写法 | 输出 |
|---|---|
| `\LessonBlock{definition}{标题}{唯一标签}{正文}{备注}` | 笔记与文章讲义使用原数学环境，课件每块一帧；备注只出现在讲者版 |
| `\LessonBlock{example}{标题}{唯一标签}{正文}{}` | 不带备注的例子；三套模板均支持 theorem 等环境 |
| `\LessonReading{补充说明}` | 只用于笔记与文章讲义 |

正文使用三套模板共有的数学命令，长证明拆成适合演示的短块。此入口只处理两份自包含文本源码，不自动收集外部图片与其他子文件。自定义课程执行两遍 XeLaTeX 并检查日志；内容检查只适用于内置样例。
