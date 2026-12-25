# 工作区总览

## 运行方式

在网页或 Qt 面板选择「工作区总览」。命令行可从工具仓库运行以下只读命令。

```
python -X utf8 tools/workspace_view.py
python -X utf8 tools/workspace_view.py --kind terms --query field
python -X utf8 tools/workspace_view.py --kind theorem --book <书名>
```

## 命令行实际输出

总览返回 projects、books、styles 与 missing。检索返回 results、scanned、total、counts、errors、seconds。每条命中保留相对路径和行号。

## 各选项功能

- terms 按术语表的中译列所在表格查找。symbols 查宏定义，保留大小写。
- definition、theorem、proof 查相应环境及后续最多五行，属于本地文本索引。
- source 查来源、登记、台账和正文。须给关键词。多个词以空格分开，均须匹配。
- 选定一本书最多显示 150 条，跨书每书展示前 15 条，总数包含未展示部分。

## 行为细节

只读发现笔记、模板、学校、教学、工具和归档项目。不自动获取远端信息。样式只比较已登记的同源组。检索按需从本地文件构建结果，原书在工作台按台账页码定位，不抽取整本 PDF。环境命中不代表数学依赖或复核结论。
