---
name: example-note
template: Math-Note
levels: chapter, section, subsection
---

<!--
大纲示例，可直接复制改写。要点：
1. 顶部 --- 之间是元信息块，可省略 name、template、levels，省略后在交互中询问。
2. levels 写预设名或由外到内的命令序列，每个命令对应一层目录；常用 textbook = chapter, section, subsection，two-level = chapter, section。
3. 标题层级对应目录层级：# 为最外层，逐级向下，不跳级。
4. 每行写「目录名 | 中译名」：目录名用英文，不必写编号，脚本按顺序补全；中译名写入 chapter、section、subsection 等标题命令。
5. 本示例使用 textbook 模式：一级写入 main.tex 的 chapter，二级为 section，三级为 subsection；需要部分、章、节时写 levels: part, chapter, section。
-->

# Description_of_Formal_Mathematic | 数学的形式化描述
## Terms_and_relations | 项与关系
### Terms | 项
### Formative_constructions | 合式构造
## Substitution | 替换
### Criteria_of_substitution | 替换的判定

# Set_Theory | 集合论
## Collectivizing_relations | 集合化关系
### The_relation_of_membership | 属于关系
