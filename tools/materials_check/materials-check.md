# materials_check —— 素材收口核对

对 `Materials/` 中按目切出的页图做五项独立检查：库内自洽、目录全集、页码偏移、干跑对盘与判词新鲜度。任一项不通过都不等于图切错，需按提示逐条判断。

## 用法

```text
python -X utf8 WorkingTools/tools/materials_check/materials_check.py --all
python -X utf8 WorkingTools/tools/materials_check/materials_check.py --book <书> --heads
python -X utf8 WorkingTools/tools/materials_check/materials_check.py --book <书> --disk <dump.jsonl>
```

不带检查开关时运行 `manifest` 与 `toc`；`--all` 运行除 `disk` 外的全部检查，`disk` 需显式指定 dump 路径。`--root` 指定工作区根（默认取公共工作区配置）；`--ebook-root` 指定 PDF 所在层（默认尝试 `<工作区旁>/电子书/00_Bourbaki` 与 `<工作区旁>/电子书`）；`--state-dir` 默认 `<root>/.workbuddy`；`--json` 输出各书逐项结果。跳过检查不计为通过。

退出码：`0` 无问题；`1` 发现问题；`2` 输入错误或未找到书；`3` 缺前置资料未完成。

## 检查项

| 检查 | 判据 | 依赖 |
|---|---|---|
| `manifest` | 图数等于 `cuts.json` 的 `segs` 段数；台账 `PDF 页序号` 等于 segs 首末页；`印刷页码` 按偏移复算 | 无 |
| `toc` | `TOC.md` 目表与 `Materials/C*/S*/N*` 的目集合逐节比对 | 无 |
| `heads` | 取每目起点页页眉或页脚印刷页码，与台账 `印刷页码` 比对 | 来源 PDF |
| `disk` | 干跑 dump 与磁盘 `cuts.json` 逐目比较 `(start.page, start.y, segs)` | 一条 dump |
| `fresh` | `check-<书>.json` 的判词指纹等于当前图 | 状态目录 |

## 判读规则

- `manifest` 只验证库内自洽，不能证明页码偏移正确；偏移由 `heads` 验证。
- `toc` 中「磁盘有、TOC 无」多由目录不列每节末尾 nos.、附录不入正文目录或材料目录编号规则造成，需查看原页确认；可选目按数字核对，附录缺目仍需报告。
- `heads` 对每页整页取行并按纵坐标排序，只检查顶部 3 行与底部 4 行，识别纯数字、章.页、页眉首数字加全大写节名、字母前缀加章.页四种形态。节扉页与卷首页无页码时记为「无页码」，不算失败。
- 读数与台账不一致时先看差值：差 20 以上多为读到命题号、节号或段落号；差 1–3 才可能是偏移差，应打开原页核对。
- `disk` 的差异要区分边界多行、整页缺失或止点异常；附录没有节级 `cuts.json`，统计缺 cuts 时应排除 `C*/A*/` 层。
