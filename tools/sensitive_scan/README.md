# 敏感词扫描（提示词守卫 / 全库体检）

上游对整个请求做子串匹配，命中即返回 `HTTP 500 user sensitive words detected`，不重试、不指出位置，整次调用作废。本工具在发送前拦截命中，也可对现有文件做全库体检。

引擎不包含真实词条。词表放在仓库之外，默认位于 `~/.workbuddy/sensitive/`，可用 `--table-dir` 或环境变量 `SENSITIVE_TABLE_DIR` 指定；词表不进版本控制。

## 用法

```text
python scan.py --tables                     词表位置与 A/B/C 计数
python scan.py --audit <目录>                全库体检；A 级分「需处置」与「预期不可改写」
python scan.py --word 自×残 <目录>            单词分布，词可写断开形式
python scan.py --text "一段话"                单段文本
python scan.py --stdin                       从标准输入读取文本
python scan.py --sanitize f1 f2 --write      规则替换与硬断开；先备份原件
python scan.py --install-hook                写入 Codex 的 UserPromptSubmit 钩子（幂等）
```

退出码：`--audit` 与 `--text` 发现需处置的 A 级词返回 1，其余成功返回 0；`--hook` 始终返回 0，阻断由 JSON 中的 `decision: block` 实现。

## 词表与固定格式

`words.txt` 用 `# @level` 分段，词条写断开形式（词间夹 `×`），加载时拼回：

```text
# @level A
示×例
# @level B
样×例
# @level C
# 单字与极常用字不进表
```

`fixes.json` 保存语义等价的替换，无法替换的由硬断开兜底：

```json
{"rules": [{"from": "示×例", "to": "示例"}]}
```

## 分级口径

- **A 级**：实测触发上游过滤；体检判红，钩子直接阻断。
- **B 级**：同族高危但未实测；只提示不阻断，避免守卫长期误报。
- **C 级**：禁入表，仅保留说明；单字与极常用字入表会把正文改坏。

扫描输出一律打码：命中处只显示断开形式，上下文中的其他词同样处理，报告不打印原文。

## Codex 钩子

`--install-hook` 在 `~/.codex/hooks.json` 的 `UserPromptSubmit` 追加一条命令。事件键必须使用 PascalCase，写成 kebab 会被静默忽略；钩子只在新会话加载。阻断时返回 `decision: block` 与打码说明，B 级通过 `additionalContext` 提示；内部异常放行，避免守卫卡住会话。

`cc-switch` 只重写 `~/.codex/config.toml` 与本地代理路由，不修改 `hooks.json`；切换 provider 后守卫仍然生效。代理层不改写请求体，扫描发生在客户端提交前。

`check_sensitive.py` 检查提交前的本机路径与用户名，防止公开仓库泄露，与敏感词守卫分工不同。
