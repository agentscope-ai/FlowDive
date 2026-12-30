# FlowDive 诊断日志

Mac 上有两份诊断日志。先在终端打开日志，再从浮条发一条指令。

```bash
tail -F "${FLOWDIVE_LOG_DIR:-$HOME/Library/Logs/FlowDive}"/{mac,agent}.jsonl
```

| 文件 | 记录内容 | 轮转 |
| --- | --- | --- |
| [mac.jsonl](../macos/FlowDive/FlowLog.swift) | Swift 采音、截图、动作派发、播报 | 每份 8 MiB，保留当前和前一份 |
| [agent.jsonl](../agent/src/flowdive/diagnostics.py) | Python 本地识别、百炼请求、复核、后台任务 | 每份 8 MiB，保留当前和前三份 |

每行 JSON 都有 UTC 时间 `ts`、进程号 `pid`、端名 `component`、级别 `level` 和事件名 `event`。按 `turn` 关联一轮指令，用 `elapsed_ms` 看各阶段耗时。日志只留诊断元数据，分享前请检查时间和会话标识。会话历史、截图与后台文件另行保存。

## 调整开关

启动应用前设置 `FLOWDIVE_LOG_LEVEL` 和可选的 `FLOWDIVE_LOG_DIR`，Swift 会把环境传给 Python 子进程。默认 `debug` 记录逐条控制消息和计时，`info` 保留关键事件和错误。测性能时用 `FLOWDIVE_LOG_LEVEL=off make app` 同时关闭两端的新日志。已有文件仍保留。

## 从症状选日志

| 现象 | 先查 | 下一步 |
| --- | --- | --- |
| 浮条连接失败 | Swift 的 `agent.launch`、`agent.exit` | 查 Python 的 `process.ready` 和 `ws.reject`，核对[启动握手](protocol.md) |
| 开麦后没有字幕 | `asr.start` 和 `audio.permission` | 分清[本地与百炼识别](#定位一次语音请求)，再查当前 `stream` |
| 有定稿却没有动作 | `voice.final`、`turn.submit` | 查 `turn.command`、`desktop.receipt` 和 [`outcome`](protocol.md#动作回执) |
| 长时间显示「正在核对」 | `http.chat.start` 的 `mode=slow` | 按 `request` 看请求耗时，按 `turn` 查 `review.result` 与 `screen.recheck` |
| 看到回答却没有声音 | `app.launch` 的 `speech_enabled`、`tts.preference` 的 `enabled` | [语音播报](macos.md#语音播报)默认关闭，开麦不会打开它。开启后用下一条指令查 `debug` 级别的 `tts.enqueue` |
| 播报只响了一下 | `tts.pause` 或 `tts.stop` | 对照开口、过滤、接管和停止事件，见[播报与插话](#播报与插话) |

## 定位一次语音请求

1. 看 `app.launch` 的 `screen`、`accessibility` 和 `mic_permission`。麦克风以 `audio.permission` 的 `allowed` 为准。`screen.permission_denied` 表示共享被拒。`accessibility.settings` 的 `ok` 只表示系统接受跳转，实际授权查 `accessibility.changed`。
2. **默认本地识别**从 `asr.start` 的 `kind=local` 和 `stream` 开始查。Swift 的 `socket.sent` 先发 `listen`，等 `socket.received` 收到 `kind=asr`、`state=ready` 才开始采音。后续关注 `started`、`partial`、`final`、`discarded`、`unconfirmed` 或 `error`。Python 首次加载看 `asr.prepare.start` 和 `asr.prepare.end`，每次解码看 `asr.decode.end`。调试日志中 `asr.classified` 的 `kind` 和 `discarded` 记录事件类型和过滤结果。以定稿为准，丢弃时 Swift 应收到 `discarded` 并记录 `voice.discard`。缺模型时按[安装说明](macos.md#共享与权限)处理。音频走[二进制消息](protocol.md#本地语音识别)，不逐包写日志。
3. **可选百炼识别**按 `stream` 找 `speech.connect`、`speech.ready`、`asr.input`。检查 `asr.audio` 每秒统计的 `peak` 和音频时长。连续三秒全零时检查输入设备、静音和 `audio.channel`。上传停滞看 `asr.stalled`，服务错误看 `speech.service_error` 或 `speech.failed`。
4. 两种方式都用 `voice.begin` 关联 `stream` 和预读 `turn`。`voice.final` 的 `accepted=true` 表示定稿通过文字过滤，`filtered=true` 表示被过滤。是否正式提交看 `turn.submit`。若没有，检查 `voice.ignored`、`voice.unconfirmed` 或 `turn.stop`。

## 定位模型请求和复核

按 `turn` 搜索 `agent.jsonl`。语音预读先在本机准备历史和截图，`prefill.preview.start` 与 `prefill.preview.end` 是预读的起止。`prefill.local` 中 `messages` 是复用的历史消息数，`reused` 表示预读和正式 JPEG 是否一致。定稿后才会为本轮发起模型请求。

| 事件 | 如何判断 |
| --- | --- |
| `http.chat.start` | `model` 来自本轮 `start`，`mode=fast` 生成一步指令，`mode=slow` 复核证据。每次 HTTP 调用有独立 `request` |
| `codex.running` | 用 `task` 区分委派编号与 `compact`。对照发起任务那一轮的 `model`，切换助手模型后正在运行的任务沿用原选择 |
| `http.headers`、`inference.first_token`、`http.chat.end` | 分别查看响应头、首段可见文字和整次请求耗时。异常看 `http.chat.failed` 或 `http.chat.cancelled` |
| `inference.usage` | 服务返回的 token 用量。仅当服务提供 `cached_tokens` 时才可据此判断缓存命中。本地复用 JPEG 无法保证命中 |
| `turn.command` | `step`、`frame`、`verb` 标记本步选择。`say` 先显示再复核，`done` 等待复核通过才提交 |
| `review.result` | `reason` 为 `reply`（已显示回答）、`completion`、`unknown`、`cycle` 或 `limit`，`state` 为 [`complete`、`continue` 或 `uncertain`](commands.md#完成与复核) |
| `screen.recheck` | 首次核对通过或插话恢复时比较 JPEG 和鼠标。`changed=true` 可能由鼠标移动、时钟或闪烁光标引起 |
| `turn.status` | `thinking`、`waiting`、`say` 仍在进行。用同一 `turn` 查后续动作或最终状态。`done` 已完成，`hold` 已暂停 |

例如输入一次文字会出现[三次截图](protocol.md#完成前的最后一帧)，并调用两次 Fast、一次 Slow。若画面改变，最多再复核一次。第二次通过后直接结束。截图一致无法证明画面外的结果。

## 核对桌面是否重复执行

- 按 `turn` 和动作编号配对。Swift 的 `action.start`、`action.receipt` 用 `id`，Python 的 `desktop.receipt` 把同一个编号放在 `request`。按不同动作编号计数，额外截图不会重发输入。
- 文字输入时，`keyboard.selection_unsupported` 表示同一焦点控件两次都明确不支持文字选区，允许在通过其他检查后输入。`keyboard.selection_changed` 和 `keyboard.selection_unavailable` 分别表示选区变化和读取失败，均不发出输入。日志不包含选区文字或位置。
- `not_run` 表示没有投递。应用查找看 `open.lookup` 的候选数和匹配数，以及回执的 `reason`。窗口变化看 `window.changed`，键盘焦点或共享范围异常看 `keyboard.focus_rejected`、`keyboard.off_display`。`sent` 和 `unknown` 都要结合后续画面判断。
- `screen.encoded` 的 `capture_ms` 是取图耗时，[`after_ms`](protocol.md#动作回执) 是动作返回到采集画面的间隔。`cursor_x`、`cursor_y` 是共享屏截图中的箭头尖端，屏外或采样失败时省略。`screen.retry` 表示同一次取图最多补拍两次。
- 后台任务另按 `session` 和 `task` 查 `delegate.state`，压缩看 `compact.trigger`。

## 定位指令格式错误

`command.invalid` 的 `reason` 区分格式、按键和坐标等错误，`attempt=1` 且 `retry=true` 表示将请求一次纠正。`command.parsed` 的 `normalized=true` 表示已清理空格，`attempt=2` 表示第二次生成通过解析。详见[格式纠错](commands.md#格式纠错)。

## 区分暂停和取消

`voice.begin` 的 `active` 是原前台编号。Python 的 `voice.pause` 表示暂缓派发。过滤语气词或疑似回声后按预读编号找 `voice.discard`，按原编号看 `screen.recheck`。有效补充会产生新的 `turn.submit`，旧轮次记录 `turn.interrupt` 和 `replacing=true`。明确停止、用户接管或 `voice.unconfirmed` 且 `echo=false` 时查看 Swift 的 `turn.stop`。

## 语音定稿超时

默认本地识别由 Silero VAD 按 300 ms 静音断句。以下事件仅适用于[百炼识别](../macos/FlowDive/Speech/ASR.swift)。按 `stream` 和 `item` 匹配每句话。

- 对照 `asr.config` 和 `speech.ready`，确认 `server_silence_ms=400`、`server_threshold=0.4`。用 `asr.vad_start` 与 `asr.vad_stop` 的音频位置估算句长，通知到达时间会受网络影响。
- 未收到结束事件时，连续低音量 1200 ms 且识别 1600 ms 无变化会触发一次 `asr.finish_requested`。持续有声但识别 6 秒无进展时也会请求收尾，`expired=true` 时只留草稿。
- 从云端报告结束或本机请求收尾中较早的时刻起等 2500 ms。仍无定稿则记 `asr.final_timeout` 并停止本轮。迟到结果无法触发操作。
- `asr.final` 的 `forced` 表示 Mac 已请求收尾，`late` 标记超时，`stop_to_final_ms` 是收到云端结束通知到定稿的间隔。`asr.renew` 记录续接时的新旧流。

配置 `DASHSCOPE_API_KEY` 后运行 `conda run -n reme bash tests/live/voice.sh vad` 对比断句，换成 `continuation` 测试补充和改口。后者检查预读先启动、定稿后才发模型请求，拦截所有桌面动作并回传 `not_run`。`early=before-audio` 表示原动作在第二段首包前到达，`before-vad` 表示首包已发、开口通知还在路上。历史结果见[断句对照](live-validation.md#百炼断句对照)和[连续语音联调](live-validation.md#连续语音联调)。

## 播报与插话

在 `mac.jsonl` 中，`app.launch` 的 `speech_enabled` 是启动时的播报开关，`speech_configured` 仅表示是否配置了百炼密钥。开关变化看 `tts.preference` 的 `enabled`，播报中关闭还会有 `tts.stop`，其 `kind=disabled`。

按 `stream` 对齐同一次 TTS 的所有句子，按时间对照识别流的 `voice.begin`。同一个流的第一批音频只切出最多 20 ms 作为播放标记，后续按最长 100 ms 的音频片段排队，减少暂停和切换音频设备时尚未确认的部分。

| 事件 | 含义 |
| --- | --- |
| `tts.first_audio` / `tts.done` | 这一句的首包已入队 / 百炼已合成这一句。二者都不代表设备已播完 |
| `tts.playback_start` | 第一次收到播放器的 `.dataPlayedBack` 回调。减去 `buffer_ms` 可估算开始时间，`elapsed_ms` 是首段入队到处理回调的时长 |
| `tts.playback_end` | 整轮合成结束，所有音频都收到播放确认。两句间短暂空队列不会提前结束整轮 |
| `tts.pause` | Mac 收到开口通知后暂停当前播报，保留队列。首包未到时两个时长都可能为零 |
| `tts.resume` | 本轮输入被过滤，原播报继续。核对 `stream` 与暂停前相同，期间 `queued_ms` 可以增长 |
| `tts.stop` | 清空队列并取消旧合成。`kind` 区分取消、替换、错误或关闭。该流不会再次续播 |

`played_ms` 是播放器已确认播完的时长，正在播放的半包不计入。`queued_ms` 是累计入队时长。核对开口响应要看本地 `socket.received` 的 `state=started` 或百炼 `asr.vad_start` 到 `tts.pause` 的间隔，取消或续播则对照定稿和 `tts.stop`、`tts.resume`。

本地和百炼识别都可查 `voice.final` 或 `voice.unconfirmed` 的 `echo`。若为 `true`，识别文字匹配了播报进度附近的短片段，预期随后有 `voice.discard`。明确停止优先。匹配可能漏掉转写有误的回声，也可能过滤真人复述。外放时若频繁误打断，建议戴耳机复测。

这些时间反映播放器回调和停止调用。耳机音量、扬声器静音以及声波实际到达用户的时间仍需实测。云端开口信号可能先于任何播放。即使它发生在播报期间，也需要结合安静对照和用户反馈判断来源。

### 在已授权的 Mac 上复测

先 `make build` 并设置 `DASHSCOPE_API_KEY`，确认输出设备和音量。使用 [EchoTest](../macos/FlowDive/Speech/EchoTest.swift) 逐项测试百炼插话，不启动 Agent、截屏或执行桌面输入。先查权限，再按表格替换 `check`。其他模式会采音或播报。

```bash
app=macos/.build/FlowDive.app/Contents/MacOS/FlowDive
"$app" --test-echo check
```

| 模式 | 观察内容 |
| --- | --- |
| `baseline` | 不播报，将麦克风输入送到百炼，观察 5 秒内是否误触发 |
| `quiet` | 分别用耳机和扬声器播放两句话并采音。保持安静，预期能播完 |
| `inject` | 播放数数语音，用合成的「蓝色天空」代替麦克风输入，预期开口后暂停、定稿后取消 |
| `resume` | 注入「嗯」，暂停期间再排入一句。预期过滤后同一条 TTS 流续播，查看 `resumed=true` 和 `complete=true` |
| `speak` | 真实采音送到百炼。听到数数后说一次「蓝色天空」，检查打断和定稿。文字重合无法单独证明回声 |

自测播报前等待 1200 ms 安静期，`preroll` 记录期间的开口次数。正式会话没有这段等待。详见[历史复测](live-validation.md#可恢复的播报暂停)。

### 对比云端灵敏度和本地音量过滤

`"$app" --test-echo vad` 会采集 10 秒环境声，请保持安静。关麦后将同一批音频多次送到百炼。先以 400 ms 静音比较 0.2、0.4 和 0.6 三档阈值，再用选出的阈值比较 `floor=0`、104 和 260 三档音量过滤。只在自测中生效。

按 `stream` 对照 `speech.ready` 和每轮 `ok`。`onset_ms` 从首帧入队起算，`final_ms` 从末帧入队起算，缺失记为 -1。带 400 ms 积压的试次单列，详见[对照记录](live-validation.md#开口阈值与本地音量过滤)。

## 自测

在仓库根目录运行。先用[本地模型](macos.md#共享与权限)测试 Swift 与 Python 的真实音频通道。测试用系统合成语音代替麦克风，第一次开口就中断，第二次只接收一次「打开计算器」定稿，不操作桌面。

```bash
conda run --no-capture-output -n reme sh -c 'PYTHONPATH="$PWD/agent/src" FLOWDIVE_PYTHON="$CONDA_PREFIX/bin/python" FLOWDIVE_TEST_LOCAL_ASR=1 swift test --package-path macos --filter LocalSpeechTests'
```

验证百炼时先配置 `DASHSCOPE_API_KEY`。执行 `conda run --no-capture-output -n reme bash tests/live/voice.sh`，用合成声音和彩色方块验证云端识别、模型回答和合成回读。追加 `all` 还会检查「打开 QQ 音乐」指令、延迟断句和连续两轮恢复，默认不打开真实应用。

**以下命令会把 QQ 音乐切到前台。** 脚本先核对返回的指令、安装路径 `/Applications/QQMusic.app` 和标识 `com.tencent.QQMusicMac`，再请求激活并检查前台应用。结果见终端输出。

```bash
conda run --no-capture-output -n reme bash tests/live/voice.sh --activate-qq-music
```
