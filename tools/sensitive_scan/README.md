# 敏感词扫描（提示词守卫 / 全库体检）

上游对**整个请求**做子串匹配，命中即 `HTTP 500 user sensitive words detected`，不重试、不指位置，整次调用作废，会话随之中断。这个工具把命中挡在发送之前，也能对现有文件做一次体检。

引擎不含任何真实词条。词表放在仓库之外，默认 `~/.workbuddy/sensitive/`，可用 `--table-dir` 或环境变量 `SENSITIVE_TABLE_DIR` 指向别处。词表不进版本控制。

## 用法

```
python scan.py --tables                     词表位置与 A/B/C 计数
python scan.py --audit <目录>                全库体检；A 级分「需处置」与「预期不可改写」
python scan.py --word 自×残 <目录>            单词分布，词可写断开形式
python scan.py --text "一段话"                单段文本
python scan.py --stdin                       从标准输入读一段文本
python scan.py --sanitize f1 f2 --write      规则替换 + 硬断开；先备份原件
python scan.py --install-hook                写入 Codex 的 UserPromptSubmit 钩子（幂等）
```

退出码：`--audit` 与 `--text` 有需处置的 A 级返回 1，其余成功返回 0。`--hook` 永远返回 0，阻断靠 JSON 里的 `decision: block`。

## 词表格式

`words.txt` 用 `# @level` 切段，词条写断开形式（字间夹 `×`），加载时拼回：

```
# @level A
示×例
# @level B
样×例
# @level C
# 单字与极常用字不进表：进了会把正文改烂
```

`fixes.json` 放语义等价的替换，接不住的由硬断开兜底：

```json
{"rules": [{"from": "示×例", "to": "示例"}]}
```

## 分级口径

- **A 级**：实测触发上游过滤，体检判红，钩子直接阻断。
- **B 级**：同族高危但未实测，只提示不阻断，避免守卫常红没人看。
- **C 级**：禁入表，只放说明。单字与极常用字进表会把「操作」改成「操 作」。

扫描输出一律打码：命中处只显示断开形式，上下文里的其他词同样处理。报告不打印原文。

## 与 Codex、cc-switch 的关系

`--install-hook` 在 `~/.codex/hooks.json` 的 `UserPromptSubmit` 追加一条命令，事件键必须 PascalCase，写成 kebab 会被静默忽略。钩子只在新会话加载。阻断时返回 `decision: block` 与一句打码说明；B 级通过 `additionalContext` 提示；内部异常一律放行，避免守卫把会话卡死。

cc-switch 只重写 `~/.codex/config.toml` 与本地代理的路由，不碰 `hooks.json`，因此切换 provider 后守卫仍然生效，不需要在 cc-switch 里另加配置。代理层不做请求体改写，扫描点在客户端提交之前，与代理是否开启无关。

`check_sensitive.py` 管的是另一件事：提交前扫本机路径与用户名，防止推到公开仓库。两者不重叠。
