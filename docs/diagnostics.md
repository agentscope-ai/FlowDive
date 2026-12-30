# FlowDive 诊断日志

Mac 上有两份诊断日志。先在终端打开日志，再从浮条发一条指令。

```bash
tail -F "${FLOWDIVE_LOG_DIR:-$HOME/Library/Logs/FlowDive}"/{mac,agent}.jsonl
```

| 文件 | 记录内容 | 轮转 |
| --- | --- | --- |
| [mac.jsonl](../macos/FlowDive/FlowLog.swift) | Swift 采音、截图、动作派发、文字回复 | 每份 8 MiB，保留当前和前一份 |
| [agent.jsonl](../agent/src/flowdive/diagnostics.py) | Python 本地识别、模型请求、复核、后台任务 | 每份 8 MiB，保留当前和前三份 |

每行 JSON 都有 UTC 时间 `ts`、进程号 `pid`、端名 `component`、级别 `level` 和事件名 `event`。按 `turn` 关联一轮指令，用 `elapsed_ms` 看各阶段耗时。日志只留诊断元数据，分享前请检查时间和会话标识。会话历史、截图与后台文件另行保存。

## 调整开关

启动应用前设置 `FLOWDIVE_LOG_LEVEL` 和可选的 `FLOWDIVE_LOG_DIR`，Swift 会把环境传给 Python 子进程。默认 `debug` 记录逐条控制消息和计时，`info` 保留关键事件和错误。测性能时用 `FLOWDIVE_LOG_LEVEL=off make app` 同时关闭两端的新日志。已有文件仍保留。

## 从症状选日志

| 现象 | 先查 | 下一步 |
| --- | --- | --- |
| 浮条连接失败 | Swift 的 `agent.launch`、`agent.exit` | 查 Python 的 `process.ready` 和 `ws.reject`，核对[启动握手](protocol.md) |
| 开麦后没有字幕 | `asr.start` 和 `audio.permission` | 按 [`stream` 定位本机识别事件](#定位一次语音请求) |
| 有定稿却没有动作 | `voice.final`、`turn.submit` | 查 `turn.command`、`desktop.receipt` 和 [`outcome`](protocol.md#动作回执) |
| 长时间显示「正在核对」 | `http.responses.start` 的 `mode=slow` | 按 `request` 看请求耗时，按 `turn` 查 `review.result` 与 `screen.recheck` |

## 定位一次语音请求

1. 看 `app.launch` 的 `screen`、`accessibility` 和 `mic_permission`。麦克风以 `audio.permission` 的 `allowed` 为准。`screen.permission_denied` 表示共享被拒。`accessibility.settings` 的 `ok` 只表示系统接受跳转，实际授权查 `accessibility.changed`。
2. 从 `asr.start` 的 `stream` 开始查。Swift 的 `socket.sent` 先发 `listen`，等 `socket.received` 收到 `kind=asr`、`state=ready` 才开始采音。后续关注 `started`、`partial`、`final`、`discarded`、`unconfirmed` 或 `error`。Python 首次加载看 `asr.prepare.start` 和 `asr.prepare.end`，每次解码看 `asr.decode.end`。调试日志中 `asr.classified` 的 `kind` 和 `discarded` 记录事件类型和过滤结果。以定稿为准，丢弃时 Swift 应收到 `discarded` 并记录 `voice.discard`。缺模型时按[安装说明](macos.md#共享与权限)处理。音频走[二进制消息](protocol.md#本地语音识别)，不逐包写日志。
3. 连续三秒收到全零音频时浮条会提示检查输入设备。查看 `audio.start` 的 `muted` 和 `audio.channel`，确认使用了有声音的麦克风通道。
4. 用 `voice.begin` 关联 `stream` 和预读 `turn`。`voice.final` 的 `accepted=true` 表示定稿通过文字过滤，`filtered=true` 表示被过滤。是否正式提交看 `turn.submit`。若没有，检查 `voice.ignored`、`voice.unconfirmed` 或 `turn.stop`。

## 定位模型请求和复核

按 `turn` 搜索 `agent.jsonl`。语音预读先在本机准备历史和截图，`prefill.preview.start` 与 `prefill.preview.end` 是预读的起止。`prefill.local` 中 `messages` 是复用的历史消息数，`reused` 表示预读和正式 JPEG 是否一致。定稿后才会为本轮发起模型请求。

| 事件 | 如何判断 |
| --- | --- |
| `http.responses.start` | `model` 来自本轮 `start`，`mode=fast` 生成一步指令，`mode=slow` 复核证据。每次 HTTP 调用有独立 `request` |
| `codex.running` | 用 `task` 区分委派编号与 `compact`。对照发起任务那一轮的 `model`，切换助手模型后正在运行的任务沿用原选择 |
| `http.headers`、`inference.first_token`、`http.responses.end` | 分别查看响应头、首段可见文字和整次请求耗时。异常看 `http.responses.failed` 或 `http.responses.cancelled` |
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

`voice.begin` 的 `active` 是原前台编号。Python 的 `voice.pause` 表示暂缓派发。过滤语气词或背景音乐后按预读编号找 `voice.discard`，按原编号看 `screen.recheck`。有效补充会产生新的 `turn.submit`，旧轮次记录 `turn.interrupt` 和 `replacing=true`。明确停止、用户接管或 `voice.unconfirmed` 时查看 Swift 的 `turn.stop`。

## 自测

在仓库根目录运行。先用[本地模型](macos.md#共享与权限)测试 Swift 与 Python 的真实音频通道。测试用系统合成语音代替麦克风，第一次开口就中断，第二次只接收一次「打开计算器」定稿，不操作桌面。

```bash
conda run --no-capture-output -n reme sh -c 'PYTHONPATH="$PWD/agent/src" FLOWDIVE_PYTHON="$CONDA_PREFIX/bin/python" FLOWDIVE_TEST_LOCAL_ASR=1 swift test --package-path macos --filter LocalSpeechTests'
```

要同时验证本地识别和真实模型，先用 `source .env` 加载配置，再运行 `python tests/live/foreground.py --speech`。测试使用合成语音和模拟播放器，检查播放时点击一次、暂停时不点击。模型请求可能产生费用。
