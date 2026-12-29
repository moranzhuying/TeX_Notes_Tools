# 工作区总览

## 用法

在网页或 Qt 面板选择「工作区总览」。也可从工具仓库运行只读命令：

```text
python -X utf8 tools/workspace_view.py
python -X utf8 tools/workspace_view.py --kind terms --query field
python -X utf8 tools/workspace_view.py --kind theorem --book <书名>
```

总览返回 `projects`、`books`、`styles` 与 `missing`；检索返回 `results`、`scanned`、`total`、`counts`、`errors` 与 `seconds`，每条命中保留相对路径与行号。

## 检索类型

- `terms`：按术语表中译列所在表格查找；`symbols` 查宏定义，保留大小写。
- `definition`、`theorem`、`proof`：查相应环境及后续最多五行，属于本地文本索引。
- `source`：查来源、登记、台账与正文，必须提供关键词；多个词用空格分隔且全部匹配。
- 选定一本书最多显示 150 条；跨书检索每书展示前 15 条，总数包含未展示部分。

## 行为

只读发现笔记、模板、学校、教学、工具与归档项目，不获取远端信息。样式只比较已登记的同源组。检索按需从本地文件构建结果；原书在工作台按台账页码定位，不抽取整本 PDF。环境命中只表示文本出现，不表示数学依赖或复核结论。
