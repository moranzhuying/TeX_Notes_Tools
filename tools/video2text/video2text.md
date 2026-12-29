# 视频转文字（video2text）

将没有字幕的 B站或 YouTube 讲座视频转换为带时间戳的纯文本，供后续整理为 LaTeX 笔记。处理过程在本地运行，默认先取字幕，只有明确允许时才使用本地 Whisper 转写。

## 工作流程

1. 探测字幕：使用 yt-dlp 的字幕探测能力。有可用字幕时下载并解析，生成带时间戳的文本。
2. 无可用字幕时默认记录失败；只有指定 `auto`、`whisper` 或 `--force-whisper` 才下载音频并调用本地模型转写。
3. 转写音频使用 `-f ba` 直接取音频流，不转码，不依赖 ffmpeg。

字幕处理通常在数秒内完成，Whisper 转写耗时与音频时长相关，运行前应确认模式。

## 快速规则

1. 默认入口为 `python video2text.py <URL>`：自动探测字幕、识别合集、逐集增量并跳过已成功项；不要自行拆成先探测再转写的流程。同一输出根由独占锁保护，不并行运行两个实例。
2. 权威产物位于 `_data/transcripts/episodes/<稳定集ID>/transcript.txt`，同目录 manifest 记录状态与 SHA-256。按集 ID 引用，不按标题查找。
3. 失败项用 `--only-failed` 补做，只处理已记录 `failed` 或 `pending` 的集，不处理本次新发现集；不能与 `--force` 同用。
4. 以下三个选项会扩大范围或重做已有成果，执行前必须先询问用户：`--all-parts`（扩展到全部分P及同页合集）、`--force`/`--refresh`（重做已成功产物）、`--force-whisper`（放弃字幕改走转写）。

## 交互面板与命令行

交互面板：

```text
python video2text.py
```

总面板 `launcher.py` 第 13 项也进入此入口。面板提供单链接转写、批量转写、查看已转写记录、重新登录 B站、查看环境与模型状态，以及合集管理与锁诊断。已转写列表的删除入口已停用，避免标题副本与内部索引失配。

命令行：

```text
python video2text.py <URL>
python video2text.py <URL> --single
python video2text.py <URL> --force
python video2text.py <URL> --force-whisper
python video2text.py <URL> --model large-v3
python video2text.py <URL> --lang ai-zh
python video2text.py <URL> --no-cookies
python video2text.py <URL> --use-browser-cookies
python video2text.py <URL> -o D:/某目录
python video2text.py --list
python video2text.py --status
python video2text.py --login
```

常用参数：

| 参数 | 作用 |
|---|---|
| `--mode subtitles/auto/whisper` | 默认只下载字幕；`auto` 在无可用字幕时转写；`whisper` 强制转写。字幕下载或解析失败不会静默回退 |
| `--only-failed` | 只补做已记录的 `failed`/`pending` 项；不处理新发现集，不能与 `--force` 同用 |
| `--collections` | 列出本地已记录合集，不加载模型 |
| `--sync-titles ID` | 从已校验的内部转写文字同步某合集标题目录，不联网、不转写 |
| `--export-collection ID --export-to PATH` | 导出 ZIP；文件路径不得已存在，目录路径自动避让；不完整时附失败清单并返回非零 |
| `--lock-status` | 只读诊断输出根锁，不自动删锁或抢锁 |
| `--single` | 只处理当前视频；无 `p` 的 BV 选择第 1P，不展开合集；纯合集链接需使用具体视频链接 |
| `--force` / `--refresh` | 强制重做本次所选集，不改变单集或合集选择范围 |
| `--all-parts` | 即使输入带 `p` 也展开全部分P及同页合集；不能与 `--single` 同用 |
| `--force-whisper` | 忽略字幕但仍跳过已有成功集；要重做须同时加 `--force` |
| `--model NAME` / `--model-dir DIR` | Whisper 模型名与本地模型目录；默认取配置或 `_data/models/` |
| `--device` / `--compute-type` | 默认 `cpu` / `int8` |
| `--no-vad` | 关闭静音过滤（默认开启） |
| `--cookies FILE` | 指定 Netscape cookie 文件 |
| `--use-browser-cookies` | 允许直接读取日常浏览器 cookie；默认只用专用 profile 导出的 cookie |
| `--keep-audio` | 转写后保留音频文件 |
| `--drop-audio` | 转写成功后删除音频文件 |
| `--whisper-language` | 转写语言，默认 `zh`；传空字符串为自动识别 |

## 合集识别与增量

- 无 `p` 的完整 B站 BV 链接自动识别分P及公开元数据提供的同页合集（`ugc_season`），并展开每个 BV 内的分P。
- 显式 `?p=N` 默认只处理该集；`--all-parts` 用于扩展范围。B站空间合集、列表及其他 playlist 使用 `extract_flat=in_playlist` 分页读取完整元信息，不下载视频、不设集数上限。
- 每次重新发现当前成员，只补新增、失败、pending、文件缺失或空文件、SHA-256 不匹配的集。标题修改、重排与重复成员不重复转写；移除成员的文件不自动删除。
- 集身份使用 BV+cid，或 extractor 加稳定条目 ID；缺少稳定 ID 时使用规范 URL 哈希，不使用标题或序号。同名视频写入不同身份目录。
- 成功记录必须核验非空产物并保存 SHA-256。manifest 逐集原子写入；异常或 `Ctrl+C` 保留已成功集，下次自动补做未完成集。损坏或不安全的 manifest 拒绝覆盖。
- 同一输出根通过独占锁禁止并发处理。正常异常与 `Ctrl+C` 自动释放锁；强制结束进程可能留下锁，须确认对应进程已退出后人工处理，工具不抢锁。`--lock-status` 核对 PID 存活以及属主进程创建时间是否晚于锁写入时间，避免 PID 复用误判。
- 旧标题目录与外部批处理产物不隐式导入、覆盖或搬迁；缺少身份与哈希记录时不得按文件名猜测。合集元信息不完整或不可访问时拒绝记为成功。字幕与音频探测均设置 `noplaylist=True`。

## 可靠性与恢复

- 默认 `download.mode = subtitles`，只有显式 `--mode auto`、`--mode whisper` 或 `--force-whisper` 才启用语音识别。探测与字幕下载有限重试；下载或解析失败、指定语言缺失、空字幕分别记录，不等同于无字幕回退。
- 过滤弹幕与评论轨，支持 B站 JSON、YouTube JSON3、SRT 与短时间戳 VTT。字幕 CookieJar 按域名、路径与有效期匹配，校验 HTTPS 与重定向，不向任意字幕地址附加登录 Cookie。
- 正文与 manifest 都先写同目录临时文件再原子替换；写入失败保留旧内容。失败原因在 manifest 中保存安全分类，不持久化含请求凭据的异常。
- 音频保存在每集 `.audio-cache/`，凭源链接、大小与 SHA-256 验证后复用；固定暂存目录支持下载器续传。身份未知的旧 `audio.*` 不复用、不移动；损坏缓存拒绝覆盖并提示先备份处理。
- 转写阶段输出心跳，报告加载、解码、转写进度、百分比、耗时与当前音频位置；ETA 根据本次已完成速率推算，样本不足时显示「待测速」。
- Whisper 默认按 5 分钟无重叠音频块保存独立检查点，中断最多重做当前未提交块；检查点绑定音频摘要、模型来源与转写参数，绑定变化不复用旧结果。损坏检查点拒绝覆盖。分块识别可能影响句子边界，不保证与整段推理逐字一致。
- `--force --mode whisper` 新建转写代际，不复用旧完成检查点；该次中断后，不带 `--force` 且保持相同模式和参数重跑可恢复活动代际；再次 `--force` 则另开新代际。旧检查点保留，不自动清理。
- `--drop-audio` 只在文字成功后清理已验证的音频缓存，保留检查点与未知文件；下次需要音频会重新下载。强制结束进程可能残留主锁或音频缓存锁，`--lock-status` 同时列出两者，不自动抢锁。
- 缓存只验证本地字节与源身份，不联网探测远端音频是否替换；检查点先解码整段音频，长课程需要相应内存。离线模拟测试不等同于真实硬件上的识别验收。

## 输出格式

日常阅读使用 `<数据目录>/transcripts/<合集标题>/`：合集按当前集序在同一层放 TXT，文件名由补零序号与安全处理后的视频标题组成，同名时加稳定后缀；单集使用 `<视频标题>/<视频标题>.txt`。增量运行会同步标题副本；离线补同步使用 `python video2text.py --sync-titles <合集ID>`。标题副本与权威内部产物内容相同，但不移动或删除原件；已登记文件被外部修改时拒绝覆盖。合集或分集改名后，旧管理副本暂留且不自动删除，以当前索引为准。

内部断点、音频缓存与增量判断以 `<数据目录>/transcripts/episodes/<稳定集ID>/transcript.txt` 及同根 `.video2text-manifest.json` 为准；`-o` 替换输出根目录。文本格式：

```text
# 转写来源：B站/YouTube 字幕（语言码 ai-zh）
# 标题：拓扑（专业版）5：超滤与紧的刻画证亚历山大子基定理（黄书棋）
# 时长：02:50:30

[00:00:02] 上次讲了什么度量空间或者维度量空间
[00:00:09] 第二可数等价于可分等价零的咯
```

时间戳为 `[HH:MM:SS]`，文件统一 UTF-8 无 BOM、LF。

## 配置

复制 `video2text.conf.example` 为 `video2text.conf` 后修改：

| 段 | 键 | 说明 |
|---|---|---|
| `paths` | `python` | 运行解释器；留空自动探测 |
| `paths` | `data` | 数据目录；留空使用脚本同级 `_data` |
| `whisper` | `model`、`device`、`compute_type` | 模型名与运行设备；无独显用 `cpu` / `int8` |
| `whisper` | `vad`、`language`、`prompt` | 静音过滤、转写语言与领域术语提示 |
| `download` | `browser`、`use_browser_cookies` | 扫码登录浏览器通道；是否读取日常浏览器 Cookie，默认 false |
| `download` | `mode`、`subtitle_retries`、`keep_audio` | 下载模式、字幕重试次数（0–5）、是否保留音频 |

## 注意

- 自动字幕对人名与音译词常有多种错误写法，整理笔记时附术语表并由模型统一校对。
- 长音频转写偶尔重复同一句；已启用 `condition_on_previous_text=False` 缓解，整理时仍需删重。
- B站匿名请求返回空字幕列表，取字幕须登录；工具使用专用 profile 扫码登录一次并长期复用，不借用日常浏览器登录态。
- `faster-whisper` 依赖 PyAV 解码；PyAV 19 移除 `metadata_errors` 参数，与 faster-whisper 1.2.1 不兼容。安装时使用 `pip install yt-dlp faster-whisper "av<19"`，并可用 `--status` 检查版本。
- 模型默认从 HuggingFace 生态下载；工具内置 `HF_HUB_DISABLE_XET=1` 以使用传统 HTTP 分发端点。模型下载到 `_data/models/` 后离线加载。

## 文件结构与离线回归

```text
WorkingTools/tools/video2text/
├── video2text.py
├── video2text.md
├── test_video2text.py
├── video2text.conf.example
├── video2text.conf       本机配置，不入库
└── _data/                运行时数据，不入库
    ├── models/
    ├── cookies/
    ├── profile/
    └── transcripts/
```

`_data/` 与本机 `.conf` 均在 `WorkingTools/.gitignore` 中排除。离线回归：

```bash
python -m unittest discover -s WorkingTools/tools/video2text -p "test_*.py" -v
```

测试使用临时目录与模拟元信息，不下载视频、不加载模型、不读取登录凭据。已成功且本地产物哈希一致的集不会再次探测远端字幕改版；需要重取字幕时使用 `--force`。匿名公开元信息接口可能受风控或网络限制，失败时保留已有状态与产物，不把未完整发现的合集记为成功。
