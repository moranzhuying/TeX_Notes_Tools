# materials_check —— 素材（按目切图）收口核对

对 `Materials/` 里按目切出的页图做五项互相独立的检查：库内自洽、目录全集、页码偏移、
干跑对盘、判词新鲜度。任何一项不通过都不等于「图切错了」，要按提示逐条判定。

## 运行方式

```
python -X utf8 WorkingTools/tools/materials_check/materials_check.py --all
python -X utf8 WorkingTools/tools/materials_check/materials_check.py --book <书> --heads
python -X utf8 WorkingTools/tools/materials_check/materials_check.py --book <书> --disk <dump.jsonl>
```

不带检查开关时跑 `manifest` 与 `toc` 两项；`--all` 跑除 `disk` 以外的全部（`disk` 要显式给
dump 路径）。退出码：0 表示无问题，1 表示有问题，2 表示没找到书。

## 命令行实际输出

```
[manifest] Algebra: 图 2444 张，segs 2444 段，问题 0 条
[toc] Algebra: TOC 822 目，磁盘 822 目，TOC 有磁盘无 0，磁盘有 TOC 无 0
[heads] Spectral_Theory: 一致 206，无页码 0，不一致 0
[heads] Functions_of_a_Real_Variable: 一致 92，无页码 6，不一致 1
    C03/S01/N01 p103 台账 91 读作「1 | 0」
[fresh] Algebra: 127 节，过期 0

合计问题 0 条
```

## 各选项功能

| 选项 | 作用 | 依赖 |
| --- | --- | --- |
| `manifest` | 图数 = `cuts.json` 的 `segs` 段数；台账 `PDF 页序号` = segs 首末页；`印刷页码` 按偏移复算 | 无 |
| `toc` | `TOC.md` 目表与 `Materials/C*/S*/N*` 的目集合逐节比对 | 无 |
| `heads` | 逐目取起点页页眉/页脚**印出的页码**，与台账 `印刷页码` 比 | 来源 PDF |
| `disk` | 干跑 dump 与磁盘 `cuts.json` 逐目比 `(start.page, start.y, segs)` | 一条 dump |
| `fresh` | `check-<书>.json` 的判词指纹是否等于当前图 | 状态目录 |

`--root` 指工作区根（含 `Learning/LaTeXNotes/`），默认使用公共工作区配置。
`--json` 输出各书的逐项结果。通过、发现问题、输入错误、缺前置资料而未完成分别返回 0、1、2、3。跳过的检查不计为通过。
`--ebook-root` 指含各册 PDF 的那一层，默认试 `<工作区旁>/电子书/00_Bourbaki` 与
`<工作区旁>/电子书` 两处。`--state-dir` 默认 `<root>/.workbuddy`。

## 行为细节

- **`manifest` 只证明库内自洽**。台账两列相减本来就自洽，这一项抓的是「图数与 segs 对不上」
  与「台账页序被手改过」两类。它不证明偏移正确，偏移由 `heads` 证。
- **`toc` 的「磁盘有 TOC 无」多数不是缺件**。目录页不列每节最后几个 no.，附录也不进目录表。
  判这类差异要落到书上原页（那几行的编号就印在页面顶部），不能只看目录。
- **`toc` 使用材料中的目编号**。目录中的 `*5` 等可选目按数字 5 核对。积分论
  C07/S03 的 `3 Examples` 为组首，子目 1–8 分别对应 N03–N10，按原子目号保留缺号。
- **`toc` 单列李群与李代数的编号附录**。该书的四组附录虽在材料中使用 `S##`，
  项目 `TOC.md` 仍只收正文目录。附录期待编号取自英译本原目录，缺目仍报问题。
- **`heads` 的读数不能用固定 clip 取**。有的书把页码印在版心末行之后（离页底很远），
  有的书把页眉与正文首行并进同一个文本块。实现是整页取行、按纵坐标排序，只看顶部 3 行与
  底部 4 行，再抽四种形态：纯数字、`章.页`、页眉首数字 + 全大写节名、字母前缀 + `章.页`。
- **节扉页与卷首页不印页码**，`heads` 把它们记为「无页码」，不算失败。判定偏移要看同章
  有页码的页。
- **读数与台账不一致先看差值**：差 20 以上多是读到了命题号（`PROPOSITION 10` 的 `10`）、
  节号（`§ 5` 的 `5`）或正文段落号（`3.3`）；差 1–3 才可能是真偏移差，要打开原页看。
- **`disk` 的差异要分类**。「边界多两行」是止点没认到下一节横幅；「整页缺失」是止点拿到空页
  或末页段没生成——后者判图发现不了（它只判已落盘的图，少一张不报）。
- **附录目录不在 `C*/S*/` 的 glob 里**。`manifest` 与 `disk` 只扫 `C*/S*/`，`C*/A*/` 下的
  附录目没有节级 `cuts.json`，统计「缺 cuts」时要把这层口径分开，否则会误报。
